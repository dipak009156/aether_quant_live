"""
engine/position_tracker.py
--------------------------
Manages active positions, persistent live telemetry/Chandelier state (`live_state.json`),
tick-level Opt4 +1.5R Break-Even execution, H1-close Chandelier 2.8x ATR trailing for
`HYD5_CHAND_D1H4`, MT5 broker ticket reconciliation, and atomic CSV trade ledger.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import Settings, get_settings
from engine.catalog import get_aqlive_definitions
from engine.risk_manager import PositionSize
from engine.strategy import TradeSignal
from engine.telegram_notifier import get_telegram_notifier
from mt5.executor import MT5Executor

logger = logging.getLogger("aether.tracker")


@dataclass
class ActivePosition:
    position_id: str
    ticket_id: int
    strat_id: str
    strat_name: str
    tf: str
    symbol: str
    direction: str              # "BUY" | "SELL"
    entry_time: datetime
    entry_price: float
    initial_sl: float
    current_sl: float
    tp_price: float
    break_even_price: float
    stop_dist_usd: float
    lots: float
    is_risk_free: bool = False
    peak_r: float = 0.0
    status: str = "OPEN"        # "OPEN" | "BE_ARMED" | "TRAILING" | "CLOSED"
    initial_lots: float = 0.0
    be_excursion_r: Optional[float] = 1.5
    rscale: float = 1.0
    trail_mode: Optional[str] = None
    trail_atr_mult: Optional[float] = None
    chand_best: Optional[float] = None
    entry_bar_time: Optional[datetime] = None

    def __post_init__(self):
        if self.initial_lots <= 0.0:
            self.initial_lots = self.lots
        if self.trail_mode == "H1_CHANDELIER" and self.chand_best is None:
            self.chand_best = float(self.entry_price)


@dataclass
class ClosedTradeRecord:
    position_id: str
    ticket_id: int
    strat_id: str
    strat_name: str
    tf: str
    symbol: str
    direction: str
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    initial_sl: float
    tp_price: float
    lots: float
    stop_dist: float
    realized_pnl_usd: float
    realized_r: float
    exit_reason: str            # "TP" | "SL" | "BE" | "TRAIL" | "MANUAL"


class PositionTracker:
    """Manages active positions, Opt4 BE ticks, H1 Chandelier trailing, and live ledger."""

    LEDGER_HEADERS = [
        "position_id", "ticket_id", "strat_id", "strat_name", "tf", "symbol",
        "direction", "entry_time", "exit_time", "entry_price", "exit_price",
        "initial_sl", "tp_price", "lots", "stop_dist_usd", "realized_pnl",
        "realized_r", "exit_reason",
    ]

    def __init__(self, settings: Optional[Settings] = None, executor: Optional[MT5Executor] = None, client: Optional[Any] = None):
        self.settings = settings or get_settings()
        self.executor = executor
        self.client = client
        self.notifier = get_telegram_notifier(self.settings)

        self.active_positions: Dict[int, ActivePosition] = {}
        self.consec_losses: int = 0
        self.trade_counter: int = 0

        self.day_start_equity: float = 0.0
        self.current_day: str = ""
        self.day_closed_pnl: float = 0.0
        self.peak_equity: float = 0.0
        self.initial_balance: float = 0.0
        self.last_h1_trail_bar_iso: str = ""
        self._saved_chand_best: Dict[str, float] = {}

        self.settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.settings.DATA_DIR / "trade_ledger.csv"
        self.live_state_path = self.settings.DATA_DIR / "live_state.json"
        self._init_ledger()
        self._load_live_state()

    def _init_ledger(self) -> None:
        if not self.ledger_path.exists():
            with open(self.ledger_path, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(self.LEDGER_HEADERS)
        else:
            self._sanitize_ledger_file()

    def _sanitize_ledger_file(self) -> None:
        try:
            clean_rows = []
            dropped = 0
            with open(self.ledger_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                fieldnames = list(reader.fieldnames or []) or list(self.LEDGER_HEADERS)
                for row in reader:
                    try:
                        entry_p = float(row.get("entry_price", 0.0) or 0.0)
                        pnl = float(row.get("realized_pnl", 0.0) or row.get("realized_pnl_usd", 0.0) or 0.0)
                    except (ValueError, TypeError):
                        entry_p = 0.0
                        pnl = 0.0
                    if entry_p <= 0.0 or abs(pnl) > 50000.0:
                        dropped += 1
                        continue
                    clean_rows.append(row)
            if dropped > 0:
                tmp_path = self.ledger_path.with_suffix(".csv.tmp")
                with open(tmp_path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(clean_rows)
                tmp_path.replace(self.ledger_path)
                logger.warning(f"Sanitized ledger: dropped {dropped} malformed rows")
        except Exception as e:
            logger.error(f"Ledger sanitization error: {e}")

    def register_position(
        self,
        signal: TradeSignal,
        sizing: PositionSize,
        ticket_id: int,
        fill_price: float,
        now_utc: Optional[datetime] = None,
    ) -> None:
        self.trade_counter += 1
        pos_id = f"AQL_{self.trade_counter:04d}_{ticket_id}"
        entry_p = float(fill_price) if fill_price > 0 else float(signal.entry_price)
        be_buf = float(self.settings.BE_BUFFER_USD)

        if signal.stop_dist_usd > 0.0:
            is_buy = signal.direction == "BUY"
            init_sl = round(entry_p - signal.stop_dist_usd if is_buy else entry_p + signal.stop_dist_usd, 2)
            tp_p = round(
                entry_p + signal.stop_dist_usd * signal.tp_r_mult
                if is_buy
                else entry_p - signal.stop_dist_usd * signal.tp_r_mult,
                2,
            )
            be_p = round(entry_p + be_buf if is_buy else entry_p - be_buf, 2)
        else:
            init_sl = float(signal.initial_sl)
            tp_p = float(signal.tp_price)
            be_p = float(signal.break_even_price)

        entry_now = now_utc or datetime.now(timezone.utc)
        bar_ts = signal.signal_time
        if bar_ts.tzinfo is None:
            bar_ts = bar_ts.replace(tzinfo=timezone.utc)
        else:
            bar_ts = bar_ts.astimezone(timezone.utc)

        chand_best = entry_p if signal.trail_mode == "H1_CHANDELIER" else None
        pos = ActivePosition(
            position_id=pos_id,
            ticket_id=ticket_id,
            strat_id=signal.strat_id,
            strat_name=signal.strat_name,
            tf=signal.tf,
            symbol=signal.symbol,
            direction=signal.direction,
            entry_time=entry_now,
            entry_price=entry_p,
            initial_sl=init_sl,
            current_sl=init_sl,
            tp_price=tp_p,
            break_even_price=be_p,
            stop_dist_usd=signal.stop_dist_usd,
            lots=sizing.lots,
            initial_lots=sizing.lots,
            be_excursion_r=signal.be_excursion_r,
            rscale=sizing.rscale,
            trail_mode=signal.trail_mode,
            trail_atr_mult=signal.trail_atr_mult,
            chand_best=chand_best,
            entry_bar_time=bar_ts,
        )
        self.active_positions[ticket_id] = pos
        if chand_best is not None:
            self._saved_chand_best[str(ticket_id)] = chand_best
            self._save_live_state()

        logger.info(
            f"[REGISTERED] {pos_id} (#{ticket_id}) | {signal.strat_id} {signal.direction} {sizing.lots}L @ {entry_p:.2f} | "
            f"SL {init_sl:.2f} TP {tp_p:.2f} BE_R={signal.be_excursion_r} Trail={signal.trail_mode}"
        )

    def monitor_ticks(self, bid: float, ask: float) -> None:
        """
        Real-time tick excursion loop:
          - Opt4 positions (`be_excursion_r = 1.5`): moves SL to net BE (+$0.20) once cur_r >= +1.5R.
          - All 8 Hydrogen C5 positions (`be_excursion_r = None`): untouched on intra-hour ticks.
        """
        for ticket_id, pos in list(self.active_positions.items()):
            if pos.stop_dist_usd <= 0.0:
                continue
            cur_price = bid if pos.direction == "BUY" else ask
            cur_r = (
                (cur_price - pos.entry_price) / pos.stop_dist_usd
                if pos.direction == "BUY"
                else (pos.entry_price - cur_price) / pos.stop_dist_usd
            )
            if cur_r > pos.peak_r:
                pos.peak_r = cur_r

            if pos.be_excursion_r is not None and (not pos.is_risk_free) and cur_r >= float(pos.be_excursion_r):
                success = bool(self.executor and self.executor.modify_stop_loss(ticket_id, pos.break_even_price))
                if success:
                    pos.is_risk_free = True
                    pos.status = "BE_ARMED"
                    pos.current_sl = pos.break_even_price
                    logger.info(f"[BE ARMED] #{ticket_id} ({pos.strat_id}) SL -> BE @ {pos.break_even_price:.2f}")
                    try:
                        from engine.audit_logger import get_audit_logger
                        get_audit_logger().log_breakeven_advancement(
                            ticket_id, pos.strat_id, cur_r, pos.break_even_price, pos.initial_sl
                        )
                    except Exception as e_log:
                        logger.error(f"Error logging BE advancement: {e_log}")

                    if self.notifier and self.settings.TELEGRAM_NOTIFY_BE:
                        self.notifier.notify_break_even_armed_now(pos=pos, ticket_id=ticket_id)

    def update_chandelier_trailing(
        self,
        h1_high: float,
        h1_low: float,
        h1_atr14: float,
        h1_bar_time: datetime,
        current_bid: float = 0.0,
        current_ask: float = 0.0,
    ) -> List[Dict[str, Any]]:
        """
        Closed-H1 Chandelier 2.8x ATR trailing update (`HYD5_CHAND_D1H4`):
          - Skips duplicate evaluations of the same H1 bar timestamp.
          - Skips the entry bar itself (`h1_bar_time <= pos.entry_bar_time`).
          - Updates `chand_best = max(chand_best, h1_high)` (BUY) / `min(chand_best, h1_low)` (SELL)
            and monotonically tightens SL (`chand_best -/+ 2.8 * h1_atr14`).
        """
        if h1_bar_time.tzinfo is None:
            bar_utc = h1_bar_time.replace(tzinfo=timezone.utc)
        else:
            bar_utc = h1_bar_time.astimezone(timezone.utc)

        bar_iso = bar_utc.isoformat()
        if bar_iso == self.last_h1_trail_bar_iso or h1_atr14 <= 0.0:
            return []

        updates: List[Dict[str, Any]] = []
        state_dirty = False

        for ticket_id, pos in list(self.active_positions.items()):
            if pos.trail_mode != "H1_CHANDELIER":
                continue
            ref_time = pos.entry_bar_time or pos.entry_time
            if ref_time.tzinfo is None:
                ref_time = ref_time.replace(tzinfo=timezone.utc)
            if bar_utc <= ref_time:
                continue

            mult = float(pos.trail_atr_mult or self.settings.CHANDELIER_ATR_MULT)
            prev_best = float(pos.chand_best if pos.chand_best is not None else pos.entry_price)

            if pos.direction == "BUY":
                new_best = max(prev_best, float(h1_high))
                cand_sl = round(new_best - mult * float(h1_atr14), 2)
                should_tighten = cand_sl > pos.current_sl
                # Broker safety: avoid invalid SL above live Bid
                if should_tighten and current_bid > 0.0 and cand_sl >= current_bid:
                    cand_sl = round(current_bid - 0.10, 2)
                    should_tighten = cand_sl > pos.current_sl
            else:
                new_best = min(prev_best, float(h1_low))
                cand_sl = round(new_best + mult * float(h1_atr14), 2)
                should_tighten = cand_sl < pos.current_sl
                if should_tighten and current_ask > 0.0 and cand_sl <= current_ask:
                    cand_sl = round(current_ask + 0.10, 2)
                    should_tighten = cand_sl < pos.current_sl

            if new_best != prev_best:
                pos.chand_best = new_best
                self._saved_chand_best[str(ticket_id)] = new_best
                state_dirty = True

            if should_tighten:
                ok = True if self.executor is None else self.executor.modify_stop_loss(ticket_id, cand_sl)
                if ok:
                    old_sl = pos.current_sl
                    pos.current_sl = cand_sl
                    pos.status = "TRAILING"
                    if (pos.direction == "BUY" and cand_sl >= pos.entry_price) or (
                        pos.direction == "SELL" and cand_sl <= pos.entry_price
                    ):
                        pos.is_risk_free = True
                    state_dirty = True
                    updates.append({
                        "ticket_id": ticket_id,
                        "strat_id": pos.strat_id,
                        "old_sl": old_sl,
                        "new_sl": cand_sl,
                        "chand_best": new_best,
                        "atr14": round(float(h1_atr14), 2),
                    })
                    logger.info(
                        f"[CHANDELIER TRAIL] #{ticket_id} ({pos.strat_id} {pos.direction}) SL {old_sl:.2f} -> {cand_sl:.2f} "
                        f"(best={new_best:.2f}, atr={h1_atr14:.2f})"
                    )
                    if self.notifier and getattr(self.settings, "TELEGRAM_NOTIFY_TRAIL", True):
                        self.notifier.send_message_fire_and_forget(
                            f"📐 *CHANDELIER TRAIL* #{ticket_id} (`{pos.strat_id}` {pos.direction})\n"
                            f"SL Tightened: `${old_sl:,.2f}` -> `${cand_sl:,.2f}` (Best `${new_best:,.2f}`)"
                        )

        self.last_h1_trail_bar_iso = bar_iso
        if state_dirty or updates:
            self._save_live_state()
        else:
            self._save_live_state()
        return updates

    def sync_open_positions(self, open_mt5_positions: List[Any]) -> None:
        """Rehydrates open MT5 positions after restart using AQ-Live catalog definitions."""
        defs = get_aqlive_definitions(self.settings.LIVE_PROFILE)
        for p in open_mt5_positions:
            ticket = int(p.ticket)
            if ticket in self.active_positions:
                continue

            direction = "BUY" if p.type == 0 else "SELL"
            comment = str(getattr(p, "comment", "") or "")
            raw_sid = comment
            for prefix in ("AQL_", "AQ5_", "A42_"):
                if raw_sid.startswith(prefix):
                    raw_sid = raw_sid[len(prefix):]
                    break
            matched_def = None
            for item in defs:
                if item["id"] == raw_sid or item["id"].startswith(raw_sid):
                    matched_def = item
                    break

            strat_id = matched_def["id"] if matched_def else (raw_sid or "REHYDRATED_MT5")
            strat_name = matched_def["name"] if matched_def else f"Managed Position #{ticket}"
            strat_tf = str(matched_def.get("tf", "H1")) if matched_def else "H1"
            be_r: Optional[float] = matched_def.get("be_r", None) if matched_def else None
            trail_mode: Optional[str] = matched_def.get("trail_mode", None) if matched_def else None
            trail_mult: Optional[float] = matched_def.get("trail_atr_mult", None) if matched_def else None

            entry_p = float(p.price_open)
            sl_p = float(p.sl)
            tp_p = float(p.tp)
            stop_dist = abs(entry_p - sl_p) if sl_p > 0 else 5.0
            be_price = round(entry_p + (self.settings.BE_BUFFER_USD if direction == "BUY" else -self.settings.BE_BUFFER_USD), 2)

            is_rf = bool(sl_p > 0 and ((direction == "BUY" and sl_p >= entry_p) or (direction == "SELL" and sl_p <= entry_p)))
            chand_best = self._saved_chand_best.get(str(ticket), entry_p if trail_mode == "H1_CHANDELIER" else None)

            self.active_positions[ticket] = ActivePosition(
                position_id=f"TR_{ticket}",
                ticket_id=ticket,
                strat_id=strat_id,
                strat_name=strat_name,
                tf=strat_tf,
                symbol=getattr(p, "symbol", self.settings.SYMBOL),
                direction=direction,
                entry_time=datetime.fromtimestamp(p.time, tz=timezone.utc) if getattr(p, "time", 0) else datetime.now(timezone.utc),
                entry_price=entry_p,
                initial_sl=sl_p,
                current_sl=sl_p,
                tp_price=tp_p,
                break_even_price=be_price,
                stop_dist_usd=stop_dist,
                lots=float(p.volume),
                initial_lots=float(p.volume),
                is_risk_free=is_rf,
                status="TRAILING" if trail_mode == "H1_CHANDELIER" else ("BE_ARMED" if is_rf else "OPEN"),
                be_excursion_r=be_r,
                trail_mode=trail_mode,
                trail_atr_mult=trail_mult,
                chand_best=chand_best,
            )
            logger.info(f"[REHYDRATED] Ticket #{ticket} ({strat_id} {direction}) BE_R={be_r} Trail={trail_mode}")

    def reconcile_positions(
        self,
        open_mt5_tickets: Optional[set[int]],
        now_utc: Optional[datetime] = None,
    ) -> None:
        if open_mt5_tickets is None:
            return
        closed_tickets = [t for t in self.active_positions if t not in open_mt5_tickets]
        now_dt = now_utc or datetime.now(timezone.utc)

        for ticket_id in closed_tickets:
            pos = self.active_positions.pop(ticket_id)
            self._saved_chand_best.pop(str(ticket_id), None)
            pos.status = "CLOSED"

            orig_lots = pos.initial_lots if pos.initial_lots > 0 else pos.lots
            risk_usd = max(0.01, pos.stop_dist_usd * self.settings.CONTRACT_SIZE * orig_lots)

            realized_pnl_mt5 = None
            exit_p_mt5 = None
            exit_comment_mt5 = None
            client = self.client or getattr(self.executor, "client", None)
            if client and hasattr(client, "get_closed_deal_info"):
                realized_pnl_mt5, exit_p_mt5, exit_comment_mt5 = client.get_closed_deal_info(ticket_id)

            if realized_pnl_mt5 is not None:
                realized_pnl = round(realized_pnl_mt5, 2)
                exit_p = round(exit_p_mt5, 2) if exit_p_mt5 is not None else pos.current_sl
                realized_r = round(realized_pnl / risk_usd, 2) if risk_usd > 0 else 0.0
                comment_lower = (exit_comment_mt5 or "").lower()
                if "tp" in comment_lower or realized_r >= 1.4:
                    exit_reason = "TP"
                elif pos.trail_mode == "H1_CHANDELIER" and realized_r > -0.8:
                    exit_reason = "TRAIL"
                elif "sl" in comment_lower or realized_r <= -0.5:
                    exit_reason = "SL"
                elif abs(realized_r) < 0.2:
                    exit_reason = "BE"
                else:
                    exit_reason = "MANUAL" if "close" in comment_lower else ("WIN" if realized_r > 0 else "LOSS")
            else:
                if pos.entry_price <= 0.0:
                    exit_reason = "BE" if pos.is_risk_free else "SL"
                    realized_pnl = 0.0
                    realized_r = 0.0
                    exit_p = pos.break_even_price if pos.is_risk_free else pos.initial_sl
                elif pos.trail_mode == "H1_CHANDELIER" and pos.current_sl != pos.initial_sl:
                    exit_p = pos.current_sl
                    mult_dir = 1 if pos.direction == "BUY" else -1
                    realized_pnl = round(orig_lots * self.settings.CONTRACT_SIZE * (exit_p - pos.entry_price) * mult_dir, 2)
                    realized_r = round(realized_pnl / risk_usd, 2)
                    exit_reason = "TRAIL"
                elif pos.is_risk_free:
                    mult_dir = 1 if pos.direction == "BUY" else -1
                    realized_pnl = round(orig_lots * self.settings.CONTRACT_SIZE * (pos.break_even_price - pos.entry_price) * mult_dir, 2)
                    realized_r = round(realized_pnl / risk_usd, 2) if risk_usd > 0 else 0.05
                    exit_reason = "BE"
                    exit_p = pos.break_even_price
                elif pos.peak_r >= 1.4:
                    tp_mult = abs(pos.tp_price - pos.entry_price) / pos.stop_dist_usd if pos.stop_dist_usd > 0 else 1.5
                    realized_pnl = round(risk_usd * tp_mult, 2)
                    realized_r = round(tp_mult, 2)
                    exit_reason = "TP"
                    exit_p = pos.tp_price
                else:
                    realized_pnl = round(-risk_usd, 2)
                    realized_r = -1.0
                    exit_reason = "SL"
                    exit_p = pos.initial_sl

            self.day_closed_pnl += realized_pnl
            if realized_r < 0 and exit_reason != "BE":
                self.consec_losses += 1
            elif realized_r > 0 and exit_reason != "BE":
                self.consec_losses = 0

            self._save_live_state()

            with open(self.ledger_path, "a", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow([
                    pos.position_id, ticket_id, pos.strat_id, pos.strat_name, pos.tf, pos.symbol,
                    pos.direction, pos.entry_time.isoformat(), now_dt.isoformat(),
                    pos.entry_price, exit_p, pos.initial_sl, pos.tp_price, orig_lots,
                    pos.stop_dist_usd, realized_pnl, realized_r, exit_reason,
                ])

            logger.info(f"Closed Trade #{ticket_id} ({pos.strat_id}) | {realized_r:+.2f}R (${realized_pnl:+.2f}) | {exit_reason}")

            try:
                from engine.audit_logger import get_audit_logger
                get_audit_logger().log_trade_closure(
                    ticket_id=ticket_id,
                    strat_id=pos.strat_id,
                    direction=pos.direction,
                    lots=pos.lots,
                    entry_price=pos.entry_price,
                    exit_price=exit_p,
                    exit_reason=exit_reason,
                    realized_pnl=realized_pnl,
                    realized_r=realized_r,
                    consec_losses=self.consec_losses,
                    remaining_positions=len(self.active_positions),
                )
            except Exception as e_log:
                logger.error(f"Error logging trade closure: {e_log}")

            if self.notifier and self.settings.TELEGRAM_NOTIFY_CLOSURES:
                self.notifier.notify_trade_concluded_now(
                    pos=pos,
                    ticket_id=ticket_id,
                    exit_p=exit_p,
                    exit_reason=exit_reason,
                    realized_r=realized_r,
                    realized_pnl=realized_pnl,
                    consec_losses=self.consec_losses,
                    remaining_positions=len(self.active_positions),
                )

    def has_active_position(self) -> bool:
        return len(self.active_positions) > 0

    def update_equity_snapshot(self, equity: float, now_utc: Optional[datetime] = None) -> None:
        if equity <= 0:
            return
        now = now_utc or datetime.now(timezone.utc)
        today_str = now.strftime("%Y-%m-%d")
        dirty = False

        if self.current_day != today_str:
            self.current_day = today_str
            self.day_start_equity = equity
            self.day_closed_pnl = 0.0
            dirty = True
            logger.info(f"[DAY ROLLOVER] {today_str} | Day Start Equity: ${equity:,.2f}")

        if self.initial_balance <= 0:
            self.initial_balance = equity
            dirty = True
        if self.day_start_equity <= 0:
            self.day_start_equity = equity
            dirty = True
        if equity > self.peak_equity:
            self.peak_equity = equity
            dirty = True
        if dirty:
            self._save_live_state()

    def _load_live_state(self) -> None:
        if not self.live_state_path.exists():
            return
        try:
            data = json.loads(self.live_state_path.read_text(encoding="utf-8"))
            self.current_day = str(data.get("current_day", "") or "")
            self.day_start_equity = float(data.get("day_start_equity", 0.0) or 0.0)
            self.day_closed_pnl = float(data.get("day_closed_pnl", 0.0) or 0.0)
            self.peak_equity = float(data.get("peak_equity", 0.0) or 0.0)
            self.initial_balance = float(data.get("initial_balance", 0.0) or 0.0)
            self.consec_losses = int(data.get("consec_losses", 0) or 0)
            self.last_h1_trail_bar_iso = str(data.get("last_h1_trail_bar_iso", "") or "")
            raw_cb = data.get("chandelier_best_by_ticket", {}) or {}
            self._saved_chand_best = {str(k): float(v) for k, v in raw_cb.items()}
        except Exception as e:
            logger.warning(f"Could not restore live_state.json: {e}")

    def _save_live_state(self) -> None:
        try:
            self.settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
            for t_id, pos in self.active_positions.items():
                if pos.trail_mode == "H1_CHANDELIER" and pos.chand_best is not None:
                    self._saved_chand_best[str(t_id)] = float(pos.chand_best)
            payload = {
                "live_profile": self.settings.LIVE_PROFILE,
                "live_account_size": float(self.settings.LIVE_ACCOUNT_SIZE),
                "current_day": self.current_day,
                "day_start_equity": round(float(self.day_start_equity), 2),
                "day_closed_pnl": round(float(self.day_closed_pnl), 2),
                "peak_equity": round(float(self.peak_equity), 2),
                "initial_balance": round(float(self.initial_balance), 2),
                "consec_losses": int(self.consec_losses),
                "last_h1_trail_bar_iso": self.last_h1_trail_bar_iso,
                "chandelier_best_by_ticket": {k: round(float(v), 2) for k, v in self._saved_chand_best.items()},
            }
            tmp_path = self.live_state_path.with_suffix(".json.tmp")
            tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp_path.replace(self.live_state_path)
        except Exception as e:
            logger.warning(f"Could not persist live_state.json: {e}")

    def compute_live_floating_pnl(self, bid: float, ask: float) -> float:
        fp = 0.0
        for pos in self.active_positions.values():
            if pos.direction == "BUY":
                fp += (bid - pos.entry_price) * pos.lots * self.settings.CONTRACT_SIZE
            else:
                fp += (pos.entry_price - ask) * pos.lots * self.settings.CONTRACT_SIZE
        return fp

    def get_drawdown_stats(self, current_equity: float, now_utc: Optional[datetime] = None) -> tuple[float, float, float, float]:
        self.update_equity_snapshot(current_equity, now_utc=now_utc)
        daily_dd_usd = max(0.0, self.day_start_equity - current_equity) if self.day_start_equity > 0 else 0.0
        daily_dd_pct = (daily_dd_usd / self.day_start_equity * 100.0) if self.day_start_equity > 0 else 0.0

        peak_ref = max(self.peak_equity, self.initial_balance, float(self.settings.LIVE_ACCOUNT_SIZE))
        peak_dd_usd = max(0.0, peak_ref - current_equity) if peak_ref > 0 else 0.0
        peak_dd_pct = (peak_dd_usd / peak_ref * 100.0) if peak_ref > 0 else 0.0
        return round(daily_dd_usd, 2), round(daily_dd_pct, 2), round(peak_dd_usd, 2), round(peak_dd_pct, 2)

    def get_active_positions_list(self) -> List[Dict[str, Any]]:
        results = []
        for p in self.active_positions.values():
            results.append({
                "position_id": p.position_id,
                "ticket_id": p.ticket_id,
                "strat_id": p.strat_id,
                "strat_name": p.strat_name,
                "tf": p.tf,
                "symbol": p.symbol,
                "direction": p.direction,
                "entry_time": p.entry_time.isoformat(),
                "entry_price": p.entry_price,
                "initial_sl": p.initial_sl,
                "current_sl": p.current_sl,
                "tp_price": p.tp_price,
                "break_even_price": p.break_even_price,
                "stop_dist_usd": p.stop_dist_usd,
                "lots": p.lots,
                "initial_lots": p.initial_lots,
                "be_excursion_r": p.be_excursion_r,
                "rscale": p.rscale,
                "trail_mode": p.trail_mode,
                "trail_atr_mult": p.trail_atr_mult,
                "chand_best": p.chand_best,
                "is_risk_free": p.is_risk_free,
                "peak_r": round(p.peak_r, 2),
                "status": p.status,
            })
        return results

    def get_trade_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        trades = []
        if not self.ledger_path.exists():
            return trades
        try:
            with open(self.ledger_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    t_dict = dict(row)
                    try:
                        entry_p = float(row.get("entry_price", 0.0) or 0.0)
                    except (ValueError, TypeError):
                        entry_p = 0.0
                    try:
                        exit_p = float(row.get("exit_price", 0.0) or 0.0)
                    except (ValueError, TypeError):
                        exit_p = 0.0
                    try:
                        pnl = float(row.get("realized_pnl", 0.0) or row.get("realized_pnl_usd", 0.0) or 0.0)
                    except (ValueError, TypeError):
                        pnl = 0.0
                    try:
                        r_mult = float(row.get("realized_r", 0.0) or 0.0)
                    except (ValueError, TypeError):
                        r_mult = 0.0
                    try:
                        lots_val = float(row.get("lots", 0.0) or 0.0)
                    except (ValueError, TypeError):
                        lots_val = 0.0
                    try:
                        dur = float(row.get("duration_minutes", 0.0) or 0.0)
                    except (ValueError, TypeError):
                        dur = 0.0
                    if dur <= 0.0:
                        e_raw = row.get("entry_time", "")
                        x_raw = row.get("exit_time", "")
                        if e_raw and x_raw:
                            try:
                                e_dt = datetime.fromisoformat(str(e_raw))
                                x_dt = datetime.fromisoformat(str(x_raw))
                                if e_dt.tzinfo is None:
                                    e_dt = e_dt.replace(tzinfo=timezone.utc)
                                if x_dt.tzinfo is None:
                                    x_dt = x_dt.replace(tzinfo=timezone.utc)
                                dur = round(max(0.0, (x_dt - e_dt).total_seconds() / 60.0), 2)
                            except (ValueError, TypeError):
                                dur = 0.0

                    t_dict["entry_price"] = entry_p
                    t_dict["exit_price"] = exit_p
                    t_dict["realized_pnl"] = pnl
                    t_dict["realized_pnl_usd"] = pnl
                    t_dict["realized_r"] = r_mult
                    t_dict["lots"] = lots_val
                    t_dict["duration_minutes"] = dur

                    if entry_p <= 0.0 or abs(pnl) > 50000.0:
                        continue
                    trades.append(t_dict)
            return trades[-limit:]
        except Exception as e:
            logger.error(f"Error reading trade ledger: {e}")
            return []

    def get_performance_summary(self) -> Dict[str, Any]:
        trades = self.get_trade_history(limit=5000)
        total_trades = len(trades)
        if total_trades == 0:
            return {
                "total_trades": 0,
                "win_rate_pct": 0.0,
                "net_r": 0.0,
                "net_pnl": 0.0,
                "wins": 0,
                "losses": 0,
                "breakevens": 0,
                "consec_losses": self.consec_losses,
            }

        def _is_be_trade(t: Dict[str, Any]) -> bool:
            reason = str(t.get("exit_reason", "") or "").strip().upper()
            if reason == "BE" or reason.startswith("BE_"):
                return True
            return float(t.get("realized_r", 0.0) or 0.0) == 0.0

        bes = sum(1 for t in trades if _is_be_trade(t))
        wins = sum(1 for t in trades if (not _is_be_trade(t)) and float(t.get("realized_r", 0.0) or 0.0) > 0)
        losses = sum(1 for t in trades if (not _is_be_trade(t)) and float(t.get("realized_r", 0.0) or 0.0) < 0)
        net_r = sum(float(t.get("realized_r", 0)) for t in trades)
        net_pnl = sum(float(t.get("realized_pnl", 0)) for t in trades)
        win_rate = (wins / total_trades * 100.0) if total_trades > 0 else 0.0

        return {
            "total_trades": total_trades,
            "win_rate_pct": round(win_rate, 2),
            "net_r": round(net_r, 2),
            "net_pnl": round(net_pnl, 2),
            "wins": wins,
            "losses": losses,
            "breakevens": bes,
            "consec_losses": self.consec_losses,
        }
