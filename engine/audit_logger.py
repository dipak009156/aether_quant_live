"""
engine/audit_logger.py
----------------------
Persistent audit logging system for Aether Quant AQ-Live (14-Bot Personal Engine).

Features:
- Persistent disk logging to `logs/aether_audit.log` and `logs/evaluations_history.jsonl`.
- Structured visual boundaries separating calendar weeks and trading days.
- Full H1/H4 evaluation history, AQ-Live candidates, Concurrency/Same-Dir gate reasons, +1.5R BE & Chandelier trail events, and closures.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, Any, List, Optional

AETHER_ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = AETHER_ROOT / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

AUDIT_TEXT_FILE = LOGS_DIR / "aether_audit.log"
AUDIT_JSONL_FILE = LOGS_DIR / "evaluations_history.jsonl"


class AuditLogger:
    _instance: Optional[AuditLogger] = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(AuditLogger, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._file_lock = threading.Lock()
        self._current_week_str: str = ""
        self._current_day_str: str = ""

        self._init_files()

    def _init_files(self):
        """Ensures log files exist and writes session header."""
        now_utc = datetime.now(timezone.utc)
        iso_year, iso_week, _ = now_utc.isocalendar()
        self._current_week_str = f"{iso_year}-W{iso_week:02d}"
        self._current_day_str = now_utc.strftime("%Y-%m-%d")

        if not AUDIT_TEXT_FILE.exists():
            with open(AUDIT_TEXT_FILE, "w", encoding="utf-8") as f:
                f.write(self._make_system_banner(now_utc))
                f.write(self._make_week_separator(now_utc))
                f.write(self._make_day_separator(now_utc))

    def _make_system_banner(self, dt: datetime) -> str:
        return (
            "\n"
            "========================================================================================================================\n"
            "AETHER QUANT AQ-LIVE — 14-BOT PERSONAL ENGINE & H1/H4 AUDIT LEDGER\n"
            f"   Session Initialized: {dt.strftime('%Y-%m-%d %H:%M:%S UTC')} | Model: AQ_LIVE (4 Opt4 Shield + 10 Hydrogen C5) | Symbol: XAUUSD\n"
            "   Logging Mode: Closed-Bar Scans, Hedging/Same-Dir Gates, +1.5R Opt4 BE, H1 Chandelier Trail, and MT5 Executions\n"
            "========================================================================================================================\n\n"
        )

    def _make_week_separator(self, dt: datetime) -> str:
        iso_year, iso_week, iso_day = dt.isocalendar()
        monday = dt - timedelta(days=iso_day - 1)
        sunday = monday + timedelta(days=6)
        return (
            "\n\n"
            "########################################################################################################################\n"
            f"📅  ==================================== [ WEEK {iso_week} | {iso_year}-W{iso_week:02d} LOGS START HERE ] ====================================\n"
            f"    TIMEFRAME: MONDAY {monday.strftime('%Y-%m-%d')} 00:00:00 UTC   ───►   SUNDAY {sunday.strftime('%Y-%m-%d')} 23:59:59 UTC\n"
            "########################################################################################################################\n\n"
        )

    def _make_day_separator(self, dt: datetime, equity: float = 0.0) -> str:
        day_name = dt.strftime("%A").upper()
        date_str = dt.strftime("%Y-%m-%d")
        eq_str = f" | Account Equity: ${equity:,.2f}" if equity > 0 else ""
        return (
            "────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n"
            f"📆  DAY: {day_name} {date_str} (UTC){eq_str}\n"
            "────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n"
        )

    def _check_time_boundaries(self, now_utc: datetime, equity: float = 0.0) -> str:
        """Returns visual separator text if week or day changed."""
        header_text = ""
        iso_year, iso_week, _ = now_utc.isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"
        day_key = now_utc.strftime("%Y-%m-%d")

        if week_key != self._current_week_str:
            self._current_week_str = week_key
            self._current_day_str = day_key
            header_text += self._make_week_separator(now_utc)
            header_text += self._make_day_separator(now_utc, equity)
        elif day_key != self._current_day_str:
            self._current_day_str = day_key
            header_text += self._make_day_separator(now_utc, equity)

        return header_text

    def log_candle_evaluation(
        self,
        eval_record: Dict[str, Any],
        active_positions_count: int = 0,
        daily_loss_pct: float = 0.0,
        static_dd_pct: float = 0.0,
        cooldown_active: bool = False
    ):
        """
        Logs a full H1 closed-candle evaluation cycle including all fired candidate signals,
        exact rejection codes, and executions.
        """
        now_utc = datetime.fromisoformat(eval_record["timestamp"]) if isinstance(eval_record.get("timestamp"), str) else datetime.now(timezone.utc)
        equity = float(eval_record.get("equity", 0.0))
        bid = float(eval_record.get("bid", 0.0))
        ask = float(eval_record.get("ask", 0.0))
        spread = float(eval_record.get("spread", 0.0))
        candidates = eval_record.get("candidates", [])
        decision = eval_record.get("decision", "NO_SIGNAL")
        reason_code = eval_record.get("reason_code", "")
        reason_detail = eval_record.get("reason_detail", "")
        exec_sigs = eval_record.get("executed_signals", [])
        if not exec_sigs and eval_record.get("executed_signal"):
            exec_sigs = [eval_record["executed_signal"]]
        exec_by_strat = {s.get("strat_id"): s for s in exec_sigs}
        rejected_by_strat = {
            r.get("strat_id"): r for r in eval_record.get("rejected_signals", [])
        }
        rejected_reasons_map = eval_record.get("rejected_reasons", {})
        max_slots = int(eval_record.get("max_open_positions", 5))
        tfs = ", ".join(eval_record.get("timeframes", ["H1", "H4"]))
        strat_count = int(eval_record.get("strategies_evaluated", 14))
        live_profile = str(eval_record.get("live_profile", "GROWTH_MAX5"))

        boundary_text = self._check_time_boundaries(now_utc, equity)

        lines = []
        if boundary_text:
            lines.append(boundary_text)

        ts_str = now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")
        hedging_str = "HEDGING_ON" if eval_record.get("allow_hedging", True) else "NO_HEDGING"

        lines.append("┌───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────")
        lines.append(f"│ ⏰  EVALUATION: {ts_str} | Bid: {bid:.2f} | Ask: {ask:.2f} | Spread: ${spread:.2f} | Equity: ${equity:,.2f}")
        lines.append(f"│ 📊  Active: {active_positions_count}/{max_slots} | Profile: {live_profile} ({hedging_str}) | PeakDD: {static_dd_pct:.2f}% | Exit: {eval_record.get('exit_mode', 'OPT4+CHAND')}")
        lines.append("├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────")

        if not candidates:
            lines.append(f"│ ⚪  [NO CANDIDATES] {strat_count} AQ-Live strategies evaluated across {tfs}. No entry conditions met on closed bars.")
        else:
            lines.append(f"│ ⚡  [CANDIDATE SIGNALS FIRED: {len(candidates)} | EXECUTED: {len(exec_sigs)}]")
            for idx, c in enumerate(candidates, 1):
                s_id = c.get("strat_id", "")
                s_name = c.get("strat_name", "")
                tf = c.get("tf", "H1")
                direction = c.get("direction", "BUY")
                entry_p = float(c.get("entry_price", 0.0))
                sl_p = float(c.get("initial_sl", 0.0))
                tp_p = float(c.get("tp_price", 0.0))
                stop_dist = float(c.get("stop_dist_usd", 0.0))
                stop_pips = stop_dist * 10.0

                sig_line = (
                    f"│   • [Candidate #{idx}] {s_id} ({s_name}) | Timeframe: {tf} | Direction: {direction} | "
                    f"Entry: {entry_p:.2f} | SL: {sl_p:.2f} ({stop_pips:.1f} pips) | TP: {tp_p:.2f}"
                )
                lines.append(sig_line)

                # Decision detail
                if s_id in exec_by_strat:
                    exec_sig = exec_by_strat[s_id]
                    t_id = exec_sig.get("ticket_id", "")
                    lots = exec_sig.get("lots", 0.01)
                    fill_p = exec_sig.get("fill_price", entry_p)
                    lines.append(f"│     ↳ 🎯 DECISION: [APPROVED & EXECUTED] Ticket #{t_id} | Lots: {lots:.2f}L | Fill Price: {fill_p:.2f}")
                elif s_id in rejected_by_strat:
                    rej = rejected_by_strat[s_id]
                    lines.append(f"│     ↳ 🛑 DECISION: [REJECTED] {rej.get('reason_code', reason_code)} — {rej.get('reason_detail', reason_detail)}")
                elif s_id in rejected_reasons_map:
                    lines.append(f"│     ↳ 🛑 DECISION: [REJECTED] {rejected_reasons_map[s_id]}")
                else:
                    lines.append(f"│     ↳ 🛑 DECISION: [REJECTED] {reason_code} — {reason_detail}")

        lines.append("└───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n")

        full_text = "\n".join(lines)

        with self._file_lock:
            with open(AUDIT_TEXT_FILE, "a", encoding="utf-8") as f_txt:
                f_txt.write(full_text)

            with open(AUDIT_JSONL_FILE, "a", encoding="utf-8") as f_jsonl:
                f_jsonl.write(json.dumps(eval_record) + "\n")

    def log_breakeven_advancement(self, ticket_id: int, strat_id: str, excursion_r: float, be_price: float, original_sl: float):
        """Logs when a position reaches the BE trigger and moves stop loss to net breakeven."""
        now_utc = datetime.now(timezone.utc)
        ts_str = now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")
        text = (
            f"[{ts_str}] 🛡️  [BREAKEVEN SHIELD ADVANCED] Ticket #{ticket_id} ({strat_id})\n"
            f"   Reached Peak Excursion: +{excursion_r:.2f}R | Stop Loss Modified: {original_sl:.2f} ──► {be_price:.2f} (Net BE + Buffer)\n"
            f"   Runner Stop Loss secured at Break-Even.\n\n"
        )
        with self._file_lock:
            with open(AUDIT_TEXT_FILE, "a", encoding="utf-8") as f_txt:
                f_txt.write(text)

    def log_trade_closure(
        self,
        ticket_id: int,
        strat_id: str,
        direction: str,
        lots: float,
        entry_price: float,
        exit_price: float,
        exit_reason: str,
        realized_pnl: float,
        realized_r: float,
        consec_losses: int,
        remaining_positions: int
    ):
        """Logs closed trade details."""
        now_utc = datetime.now(timezone.utc)
        ts_str = now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")
        pnl_symbol = "🟢" if realized_pnl > 0 else ("🟡" if exit_reason in ("BE", "BE_SHIELD", "TRAIL") else "🔴")
        text = (
            f"[{ts_str}] {pnl_symbol} [TRADE CONCLUDED] Ticket #{ticket_id} ({strat_id})\n"
            f"   Type: {direction} | Lots: {lots:.2f} | Entry: {entry_price:.2f} ──► Exit: {exit_price:.2f}\n"
            f"   Outcome: {exit_reason} | Realized PnL: ${realized_pnl:+.2f} ({realized_r:+.2f}R)\n"
            f"   Consecutive Losses: {consec_losses} | Remaining Open Positions: {remaining_positions}\n\n"
        )
        with self._file_lock:
            with open(AUDIT_TEXT_FILE, "a", encoding="utf-8") as f_txt:
                f_txt.write(text)

    def log_system_event(self, event_type: str, message: str):
        """Logs system notices, reconnects, circuit breakers, or news blackout alerts."""
        now_utc = datetime.now(timezone.utc)
        ts_str = now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")
        text = f"[{ts_str}] ℹ️  [{event_type.upper()}] {message}\n\n"
        with self._file_lock:
            with open(AUDIT_TEXT_FILE, "a", encoding="utf-8") as f_txt:
                f_txt.write(text)

    def get_full_text_log(self, max_lines: Optional[int] = None) -> str:
        """Reads formatted audit log from disk."""
        if not AUDIT_TEXT_FILE.exists():
            return "No audit logs recorded yet."
        with self._file_lock:
            try:
                with open(AUDIT_TEXT_FILE, "r", encoding="utf-8") as f:
                    if max_lines:
                        lines = f.readlines()
                        return "".join(lines[-max_lines:])
                    return f.read()
            except Exception as e:
                return f"Error reading log file: {e}"

    def get_evaluations_json_history(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Reads line-by-line JSON evaluations from disk."""
        if not AUDIT_JSONL_FILE.exists():
            return []
        records = []
        with self._file_lock:
            try:
                with open(AUDIT_JSONL_FILE, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            try:
                                records.append(json.loads(line))
                            except Exception:
                                continue
            except Exception:
                return []
        if limit and limit > 0:
            return records[-limit:]
        return records


def get_audit_logger() -> AuditLogger:
    return AuditLogger()
