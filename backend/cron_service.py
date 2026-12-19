"""
backend/cron_service.py
-----------------------
AQ-Live Orchestrator:
  - Closed-candle H1 + H4 synchronization loop
  - H1-close 2.8x ATR Chandelier trailing updates for `HYD5_CHAND_D1H4`
  - 50ms sub-second tick monitor for Opt4 +1.5R Break-Even & broker reconciliation
  - Daily 08:00 IST brief and interactive Telegram command listener
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional

import pandas as pd

from config.settings import Settings, get_settings
from engine.indicators import build_candle_features, wilder_atr_batch
from engine.position_tracker import PositionTracker
from engine.risk_manager import RiskDecision, RiskManager
from engine.strategy import StrategyEngine, TradeSignal
from engine.telegram_notifier import format_dual_time, get_telegram_notifier, ist_from_utc
from mt5.client import MT5Client
from mt5.executor import MT5Executor

logger = logging.getLogger("aqlive.cron")


class CronOrchestrator:
    def __init__(
        self,
        strategy_engine: StrategyEngine,
        risk_manager: RiskManager,
        position_tracker: PositionTracker,
        mt5_client: MT5Client,
        mt5_executor: MT5Executor,
        settings: Optional[Settings] = None,
    ):
        self.settings = settings or get_settings()
        self.strategy = strategy_engine
        self.risk = risk_manager
        self.tracker = position_tracker
        self.client = mt5_client
        self.executor = mt5_executor
        self.notifier = get_telegram_notifier(self.settings)

        if getattr(self.tracker, "executor", None) is None:
            self.tracker.executor = self.executor
        if getattr(self.tracker, "client", None) is None:
            self.tracker.client = self.client

        self.is_running = False
        self.start_time = datetime.now(timezone.utc)

        self._candle_task: Optional[asyncio.Task] = None
        self._tick_task: Optional[asyncio.Task] = None
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._telegram_cmd_task: Optional[asyncio.Task] = None

        self.last_candle_eval_time: Optional[datetime] = None
        self.last_signal: Optional[TradeSignal] = None
        self.last_evaluation: Optional[Dict[str, Any]] = None
        self.evaluation_history: deque = deque(maxlen=50)
        self._last_seen_bar: Dict[str, Any] = {}
        self._last_morning_ping_date: str = ""

    async def start(self):
        """Starts background async loops for H1/H4 evaluation, 50ms Opt4 BE monitor, and Telegram."""
        if self.is_running:
            return
        self.is_running = True
        logger.info(f"Launching AQ-Live Cron Orchestrator ({self.settings.LIVE_PROFILE})...")

        self._candle_task = asyncio.create_task(self._candle_eval_loop(), name="aqlive_h1_candle_loop")
        self._tick_task = asyncio.create_task(self._tick_monitor_loop(), name="aqlive_tick_loop")
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="aqlive_heartbeat_loop")

        if self.settings.TELEGRAM_COMMAND_LISTENER and self.notifier and self.notifier.is_enabled():
            self._telegram_cmd_task = asyncio.create_task(self._telegram_command_loop(), name="aqlive_tele_cmd_loop")

        if self.client and not self.client.is_simulated:
            try:
                import MetaTrader5 as mt5_mod
                open_pos = mt5_mod.positions_get(symbol=self.settings.SYMBOL)
                if open_pos is None:
                    open_pos = mt5_mod.positions_get()
                if open_pos:
                    matched = [
                        p
                        for p in open_pos
                        if getattr(p, "magic", None) == self.settings.MT5_MAGIC
                        or getattr(p, "symbol", "") == self.settings.SYMBOL
                    ]
                    self.tracker.sync_open_positions(matched)
            except Exception as e:
                logger.error(f"Error syncing open MT5 positions on startup: {e}")

        if self.notifier and self.notifier.is_enabled():
            try:
                acc = self.client.refresh_account_info()
                perf = self.tracker.get_performance_summary()
                self.notifier.notify_morning_status_now(
                    account=acc,
                    equity=acc.get("equity", self.settings.LIVE_ACCOUNT_SIZE),
                    balance=acc.get("balance", self.settings.LIVE_ACCOUNT_SIZE),
                    open_positions_count=len(self.tracker.active_positions),
                    total_closed_trades=perf["total_trades"],
                    win_rate_pct=perf["win_rate_pct"],
                    net_r=perf["net_r"],
                    mt5_connected=self.client.is_connected,
                    is_simulated=self.client.is_simulated,
                    is_startup=True,
                )
            except Exception as e:
                logger.error(f"Startup Telegram notice failed: {e}")

    async def stop(self):
        self.is_running = False
        logger.info("Stopping AQ-Live Cron Orchestrator...")
        for task in [self._candle_task, self._tick_task, self._heartbeat_task, self._telegram_cmd_task]:
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        logger.info("AQ-Live Cron Orchestrator stopped.")

    async def _candle_eval_loop(self):
        """Triggers evaluation shortly after each hourly H1 bar close (:00:00 + CANDLE_SYNC_OFFSET_SEC)."""
        logger.info("Starting H1/H4 synchronized candle evaluation loop...")
        while self.is_running:
            try:
                now = datetime.now(timezone.utc)
                seconds_past = (now.minute * 60) + now.second + (now.microsecond / 1_000_000.0)
                wait_seconds = (3600.0 - seconds_past) + self.settings.CANDLE_SYNC_OFFSET_SEC
                if wait_seconds <= 0:
                    wait_seconds += 3600.0

                logger.debug(f"Next H1 candle close sync in {wait_seconds:.1f}s")
                await asyncio.sleep(wait_seconds)

                if not self.is_running:
                    break

                await self.evaluate_bar_close(only_newly_closed=True)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in H1 candle evaluation loop: {e}", exc_info=True)
                await asyncio.sleep(5.0)

    async def evaluate_bar_close(self, only_newly_closed: bool = False) -> Optional[TradeSignal]:
        """Updates H1 Chandelier trailing stops then evaluates all 14 closed-bar AQ-Live models."""
        now_utc = datetime.now(timezone.utc)
        self.last_candle_eval_time = now_utc

        if not self.client.is_connected:
            self.client.connect()

        acc = self.client.refresh_account_info()
        bid, ask, current_spread = self.client.get_live_tick()
        equity = self.client.get_equity()
        free_margin = acc.get("free_margin")
        self.tracker.update_equity_snapshot(equity, now_utc=now_utc)

        mtf_features: Dict[str, dict] = {}
        required_tfs = ["H1", "H4", "D1"]
        fresh_tfs: set[str] = set()
        h1_df: Optional[pd.DataFrame] = None
        h1_bar_close: Optional[datetime] = None
        h1_age_sec: float = 0.0

        for tf in required_tfs:
            n_bars = 800 if tf == "H1" else (500 if tf == "H4" else 120)
            df = self.client.get_rates(tf, n_bars=n_bars)
            min_len = 22 if tf == "D1" else 30
            if df is not None and len(df) >= min_len:
                mtf_features[tf] = build_candle_features(df)
                if tf == "H1":
                    h1_df = df
                    last_bar_open = (
                        df["time"].iloc[-1].to_pydatetime()
                        if hasattr(df["time"].iloc[-1], "to_pydatetime")
                        else df["time"].iloc[-1]
                    )
                    if getattr(last_bar_open, "tzinfo", None) is None:
                        last_bar_open = last_bar_open.replace(tzinfo=timezone.utc)
                    bar_close = last_bar_open + timedelta(minutes=60)
                    h1_bar_close = bar_close
                    h1_age_sec = (now_utc - bar_close).total_seconds()
                    is_unseen = self._last_seen_bar.get("H1") != last_bar_open
                    self._last_seen_bar["H1"] = last_bar_open
                    if (not only_newly_closed) or self.client.is_simulated:
                        fresh_tfs.add("H1")
                    else:
                        if is_unseen and -30.0 <= h1_age_sec <= 310.0:
                            fresh_tfs.add("H1")
                elif tf == "H4":
                    last_h4_open = (
                        df["time"].iloc[-1].to_pydatetime()
                        if hasattr(df["time"].iloc[-1], "to_pydatetime")
                        else df["time"].iloc[-1]
                    )
                    if getattr(last_h4_open, "tzinfo", None) is None:
                        last_h4_open = last_h4_open.replace(tzinfo=timezone.utc)
                    h4_close = last_h4_open + timedelta(hours=4)
                    is_unseen_h4 = self._last_seen_bar.get("H4") != last_h4_open
                    self._last_seen_bar["H4"] = last_h4_open
                    if (not only_newly_closed) or self.client.is_simulated:
                        fresh_tfs.add("H4")
                    else:
                        age_sec_h4 = (now_utc - h4_close).total_seconds()
                        if is_unseen_h4 and -30.0 <= age_sec_h4 <= 310.0:
                            fresh_tfs.add("H4")
            else:
                logger.warning(f"Insufficient closed bars for {tf}: len={len(df) if df is not None else 0}")

        # 1. Update H1-close Chandelier trailing stops BEFORE opening new trades
        trail_updates: List[Dict[str, Any]] = []
        if "H1" in mtf_features and h1_df is not None:
            h1_feat = mtf_features["H1"]
            atr_w = wilder_atr_batch(pd.Series(h1_feat["H"]), pd.Series(h1_feat["L"]), pd.Series(h1_feat["C"]), 14)
            last_atr = float(atr_w.iloc[-1]) if pd.notna(atr_w.iloc[-1]) else 0.0
            last_open_t = pd.Timestamp(h1_feat["times"].iloc[-1]).to_pydatetime()
            if last_atr > 0.0 and ((not only_newly_closed) or ("H1" in fresh_tfs)):
                trail_updates = self.tracker.update_chandelier_trailing(
                    h1_high=float(h1_feat["H"][-1]),
                    h1_low=float(h1_feat["L"][-1]),
                    h1_atr14=last_atr,
                    h1_bar_time=last_open_t,
                    current_bid=bid,
                    current_ask=ask,
                )

        stale_live_manual = (not self.client.is_simulated) and (not only_newly_closed) and (h1_bar_close is not None) and (h1_age_sec > 310.0)
        stale_live_cron = (not self.client.is_simulated) and only_newly_closed and (not fresh_tfs) and (h1_bar_close is not None)
        is_stale_or_diag = stale_live_manual or stale_live_cron
        eval_dt_for_diag = h1_bar_close if (h1_bar_close is not None and not self.client.is_simulated) else now_utc
        diagnostics = self.strategy.get_market_diagnostics(mtf_features, current_spread, now_utc=eval_dt_for_diag)
        if is_stale_or_diag and isinstance(diagnostics, dict) and diagnostics.get("strategies"):
            stale_tag = (
                f"STALE_BAR ({max(0, int(h1_age_sec // 60))}m)"
                if (stale_live_manual or h1_age_sec > 310.0)
                else "ALREADY_EVALUATED"
            )
            for st_row in diagnostics["strategies"]:
                if st_row.get("status") == "READY":
                    st_row["status"] = stale_tag
        candidate_signals = (
            []
            if is_stale_or_diag
            else self.strategy.evaluate_live_candle_signals(
                mtf_features,
                current_spread,
                now_utc=eval_dt_for_diag,
                active_tfs=fresh_tfs if only_newly_closed else None,
            )
        )

        eval_record: Dict[str, Any] = {
            "timestamp": now_utc.isoformat(),
            "model": self.settings.MODEL_NAME,
            "live_profile": self.settings.LIVE_PROFILE,
            "allow_hedging": self.settings.ALLOW_HEDGING,
            "bid": round(bid, 2),
            "ask": round(ask, 2),
            "spread": round(current_spread, 3),
            "equity": round(equity, 2),
            "max_open_positions": self.settings.MAX_OPEN_POSITIONS,
            "max_same_dir_positions": self.settings.MAX_SAME_DIR_POSITIONS,
            "total_strategies": len(self.strategy.catalog),
            "strategies_evaluated": len(self.strategy.catalog),
            "timeframes": list(self.settings.SIGNAL_TIMEFRAMES),
            "exit_mode": self.settings.EXIT_MODE,
            "chandelier_updates": trail_updates,
            "diagnostics": diagnostics,
            "candidate_count": len(candidate_signals),
            "candidates": [
                {
                    "strat_id": s.strat_id,
                    "strat_name": s.strat_name,
                    "tf": s.tf,
                    "direction": s.direction,
                    "entry_price": s.entry_price,
                    "initial_sl": s.initial_sl,
                    "tp_price": s.tp_price,
                    "stop_dist_usd": s.stop_dist_usd,
                    "be_excursion_r": s.be_excursion_r,
                    "trail_mode": s.trail_mode,
                    "rscale": s.rscale,
                    "ml_prob": s.ml_prob,
                    "priority_rank": s.priority_rank,
                    "is_priority_9": s.is_priority_9,
                }
                for s in candidate_signals
            ],
            "executed_signal": None,
            "executed_signals": [],
            "rejected_reasons": {},
            "decision": (
                "DIAGNOSTIC_ONLY"
                if is_stale_or_diag
                else ("NO_SIGNAL" if not candidate_signals else "EVALUATING")
            ),
            "reason_code": (
                "STALE_BAR_NO_EXECUTION"
                if is_stale_or_diag
                else ("NO_TRIGGER" if not candidate_signals else "")
            ),
            "reason_detail": (
                f"Last H1 bar closed {max(0, int(h1_age_sec // 60))}m ago — diagnostics refreshed without stale execution"
                if is_stale_or_diag
                else ("No AQ-Live setup qualified on closed H1/H4 bar" if not candidate_signals else "")
            ),
        }

        executed_sig: Optional[TradeSignal] = None
        executed_list: List[Dict[str, Any]] = []
        last_reject_code = ""
        last_reject_detail = ""
        daily_loss_usd, daily_loss_pct, static_dd_usd, static_dd_pct = self.tracker.get_drawdown_stats(equity, now_utc)
        _ = daily_loss_usd, static_dd_usd

        if candidate_signals:
            active_positions = list(self.tracker.active_positions.values())
            for sig in candidate_signals:
                decision: RiskDecision = self.risk.evaluate_risk(
                    signal=sig,
                    active_positions=active_positions,
                    equity=equity,
                    current_spread=current_spread,
                    now_utc=now_utc,
                    free_margin=free_margin,
                )

                if decision.passed and decision.sizing is not None:
                    ticket_id, fill_price = self.executor.execute_signal(sig, decision.sizing)
                    if ticket_id is not None:
                        self.tracker.register_position(sig, decision.sizing, ticket_id, fill_price)
                        if executed_sig is None:
                            executed_sig = sig
                        executed_list.append({
                            "ticket_id": ticket_id,
                            "strat_id": sig.strat_id,
                            "strat_name": sig.strat_name,
                            "tf": sig.tf,
                            "direction": sig.direction,
                            "lots": decision.sizing.lots,
                            "fill_price": fill_price,
                            "initial_sl": sig.initial_sl,
                            "tp_price": sig.tp_price,
                            "rscale": decision.sizing.rscale,
                        })
                        if self.notifier and self.settings.TELEGRAM_NOTIFY_SIGNALS:
                            self.notifier.notify_order_opened_now(sig, decision.sizing, ticket_id, fill_price)
                        active_positions = list(self.tracker.active_positions.values())
                    else:
                        err_detail = getattr(self.executor, "last_error", "") or "Broker rejected order"
                        last_reject_code = "MT5_ORDER_FAILED"
                        last_reject_detail = f"Broker rejected {sig.strat_id}: {err_detail}"
                        eval_record["rejected_reasons"][sig.strat_id] = last_reject_detail
                else:
                    last_reject_code = decision.reason_code
                    last_reject_detail = decision.reason_detail
                    eval_record["rejected_reasons"][sig.strat_id] = f"{decision.reason_code} — {decision.reason_detail}"

            if executed_list:
                eval_record["decision"] = "TRADE_EXECUTED"
                eval_record["reason_code"] = "RISK_APPROVED"
                eval_record["executed_signals"] = executed_list
                eval_record["executed_signal"] = executed_list[0]
                if len(executed_list) == 1:
                    e0 = executed_list[0]
                    eval_record["reason_detail"] = f"Executed {e0['direction']} {e0['lots']}L on {e0['strat_id']}"
                else:
                    eval_record["reason_detail"] = f"Executed {len(executed_list)} trades: {', '.join(x['strat_id'] for x in executed_list)}"
            else:
                eval_record["decision"] = "EXECUTION_FAILED" if last_reject_code == "MT5_ORDER_FAILED" else "REJECTED"
                eval_record["reason_code"] = last_reject_code or "REJECTED"
                eval_record["reason_detail"] = last_reject_detail or "Signals blocked by AQ-Live Concurrency / Hygiene"

        self.last_signal = executed_sig
        self.last_evaluation = eval_record
        self.evaluation_history.append(eval_record)

        try:
            from engine.audit_logger import get_audit_logger
            get_audit_logger().log_candle_evaluation(
                eval_record=eval_record,
                active_positions_count=len(self.tracker.active_positions),
                daily_loss_pct=daily_loss_pct,
                static_dd_pct=static_dd_pct,
                cooldown_active=False,
            )
        except Exception as e_log:
            logger.error(f"Error persisting candle audit log: {e_log}")

        logger.info(
            f"AQ-Live Eval @ {now_utc.strftime('%H:%M:%S UTC')} | Candidates: {len(candidate_signals)} | "
            f"Decision: {eval_record['decision']} ({eval_record['reason_code']})"
        )
        return executed_sig

    async def _tick_monitor_loop(self):
        """Sub-second tick loop monitoring Opt4 +1.5R BE moves and broker ticket reconciliation."""
        logger.info(f"Starting sub-second tick loop ({self.settings.TICK_MONITOR_INTERVAL_MS}ms)...")
        reconcile_counter = 0

        while self.is_running:
            try:
                bid, ask, _ = self.client.get_live_tick()
                if bid > 0 and ask > 0:
                    self.tracker.monitor_ticks(bid, ask)

                reconcile_counter += 1
                if reconcile_counter >= 20:
                    reconcile_counter = 0
                    now = datetime.now(timezone.utc)
                    open_tickets = self.client.get_open_tickets(magic=self.settings.MT5_MAGIC)
                    if open_tickets is not None:
                        self.tracker.reconcile_positions(open_tickets, now_utc=now)
                    live_eq = self.client.get_equity()
                    self.tracker.update_equity_snapshot(live_eq, now_utc=now)

                await asyncio.sleep(self.settings.TICK_MONITOR_INTERVAL_MS / 1000.0)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in tick monitor loop: {e}", exc_info=True)
                await asyncio.sleep(1.0)

    async def _heartbeat_loop(self):
        while self.is_running:
            try:
                await asyncio.sleep(60.0)
                if not self.is_running:
                    break
                if self.settings.TELEGRAM_MORNING_PING_ENABLED and self.notifier and self.notifier.is_enabled():
                    now_ist = ist_from_utc(datetime.now(timezone.utc))
                    today_str = now_ist.strftime("%Y-%m-%d")
                    if (
                        now_ist.hour == self.settings.TELEGRAM_MORNING_PING_HOUR_IST
                        and now_ist.minute >= self.settings.TELEGRAM_MORNING_PING_MINUTE_IST
                        and self._last_morning_ping_date != today_str
                    ):
                        self._last_morning_ping_date = today_str
                        acc = self.client.refresh_account_info()
                        perf = self.tracker.get_performance_summary()
                        self.notifier.notify_morning_status_now(
                            account=acc,
                            equity=acc.get("equity", self.settings.LIVE_ACCOUNT_SIZE),
                            balance=acc.get("balance", self.settings.LIVE_ACCOUNT_SIZE),
                            open_positions_count=len(self.tracker.active_positions),
                            total_closed_trades=perf["total_trades"],
                            win_rate_pct=perf["win_rate_pct"],
                            net_r=perf["net_r"],
                            mt5_connected=self.client.is_connected,
                            is_simulated=self.client.is_simulated,
                            is_startup=False,
                        )
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Heartbeat loop error: {e}")

    async def _telegram_command_loop(self):
        logger.info("Telegram interactive command listener active (/status, /positions, /eval, /portfolio, /ledger, /help)")
        last_update_id: Optional[int] = None
        while self.is_running:
            try:
                updates = await self.notifier.get_updates_async(offset=(last_update_id + 1 if last_update_id else None), timeout=2)
                for u in updates:
                    u_id = u.get("update_id")
                    if u_id is not None:
                        last_update_id = int(u_id)
                    msg = u.get("message", {})
                    text = str(msg.get("text", "") or "").strip()
                    if not text.startswith("/"):
                        continue
                    cmd = text.split()[0].lower().split("@")[0]
                    reply = await self._handle_telegram_command(cmd)
                    if reply:
                        await self.notifier.send_message(reply)
                await asyncio.sleep(2.0)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Telegram command loop error: {e}")
                await asyncio.sleep(5.0)

    async def _handle_telegram_command(self, cmd: str) -> str:
        if cmd in ("/start", "/help"):
            return (
                "🤖 <b>AETHER QUANT AQ-LIVE // COMMANDS</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "• /status — Equity, next risk, profile & concurrency slots\n"
                "• /positions — Active trades, Opt4 BE & Chandelier Trail\n"
                "• /eval — Latest closed-bar H1/H4 macro & Micro Guard scan\n"
                f"• /portfolio — All {len(self.strategy.catalog)} AQ-Live strategies & priority map\n"
                "• /ledger — Performance metrics & recent closed trades\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⏱️ <code>{format_dual_time()}</code>"
            )
        if cmd == "/status":
            return await self._build_status_card()
        if cmd == "/positions":
            return await self._build_positions_card()
        if cmd == "/eval":
            return await self._build_eval_card()
        if cmd == "/portfolio":
            return await self._build_portfolio_card()
        if cmd == "/ledger":
            return await self._build_ledger_card()
        return f"❓ Unknown command `{cmd}`. Try /help, /status, /positions, /eval, /portfolio, or /ledger."

    async def _build_status_card(self) -> str:
        acc = self.client.refresh_account_info()
        bid, ask, spread = self.client.get_live_tick()
        eq = float(acc.get("equity", self.settings.LIVE_ACCOUNT_SIZE))
        bal = float(acc.get("balance", eq))
        mode = "Simulation" if self.client.is_simulated else "MT5 Live"
        risk_usd = eq * (self.settings.LIVE_RISK_PCT / 100.0)
        return (
            f"💎 <b>AETHER QUANT AQ-LIVE // STATUS</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Engine:</b> {'ONLINE' if self.is_running else 'PAUSED'} | <code>{self.settings.LIVE_PROFILE}</code> ({mode})\n"
            f"• <b>Account:</b> #{acc.get('login', 'N/A')} ({acc.get('server', 'N/A')})\n"
            f"• <b>Equity:</b> ${eq:,.2f} | <b>Balance:</b> ${bal:,.2f}\n"
            f"• <b>Next Trade Risk:</b> {self.settings.LIVE_RISK_PCT:.2f}% (${risk_usd:,.2f})\n"
            f"• <b>XAUUSD Tick:</b> ${bid:.2f} / ${ask:.2f} (Spread: ${spread:.2f})\n"
            f"• <b>Active Positions:</b> {len(self.tracker.active_positions)}/{self.settings.MAX_OPEN_POSITIONS} "
            f"(Max {self.settings.MAX_SAME_DIR_POSITIONS}/dir, Hedging ON)\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱️ <code>{format_dual_time()}</code>"
        )

    async def _build_positions_card(self) -> str:
        positions = self.tracker.get_active_positions_list()
        total_slots = self.settings.MAX_OPEN_POSITIONS
        if not positions:
            return (
                f"📋 <b>AQ-LIVE ACTIVE POSITIONS (0/{total_slots})</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"<i>No open positions currently active.</i>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⏱️ <code>{format_dual_time()}</code>"
            )

        cards = [f"📋 <b>AQ-LIVE ACTIVE POSITIONS ({len(positions)}/{total_slots})</b>\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
        for p in positions:
            be_r = p.get("be_excursion_r")
            trail = p.get("trail_mode")
            if p["is_risk_free"] and be_r is not None:
                mgmt = "🛡️ RISK-FREE (Opt4 BE Armed)"
            elif trail == "H1_CHANDELIER":
                mgmt = f"📐 H1 CHANDELIER (Best ${p.get('chand_best') or p['entry_price']:.2f})"
            elif be_r is None:
                mgmt = "🎯 NATIVE FIXED SL/TP"
            else:
                mgmt = f"⚠️ AT RISK (Opt4 BE @ +{float(be_r):.1f}R)"
            cards.append(
                f"• <b>#{p['ticket_id']}</b> | <b>{p['strat_id']}</b> ({p['tf']})\n"
                f"  <b>Side:</b> {p['direction']} {p['lots']:.2f}L | <b>Entry:</b> ${p['entry_price']:.2f}\n"
                f"  <b>SL:</b> ${p['current_sl']:.2f} | <b>TP:</b> ${p['tp_price']:.2f} | <b>Peak:</b> +{p['peak_r']:.2f}R\n"
                f"  <b>Mgmt:</b> {mgmt}"
            )
        cards.append(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n⏱️ <code>{format_dual_time()}</code>")
        return "\n\n".join(cards)

    async def _build_eval_card(self) -> str:
        bid, ask, spread = self.client.get_live_tick()
        ev = self.last_evaluation
        if not ev:
            return (
                f"📈 <b>AQ-LIVE EVALUATION STATUS</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• <b>Tick:</b> ${bid:.2f} / ${ask:.2f} (Spread: ${spread:.2f})\n"
                f"• <b>Status:</b> Awaiting next closed H1/H4 bar evaluation...\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⏱️ <code>{format_dual_time()}</code>"
            )

        diag = ev.get("diagnostics", {})
        cand_lines = [
            f"• <code>{c['strat_id']}</code> ({c['direction']} {c['tf']}, P={c.get('priority_rank', 1)})"
            for c in ev.get("candidates", [])[:6]
        ]
        cand_str = "\n".join(cand_lines) if cand_lines else "<i>None</i>"
        return (
            f"📈 <b>LATEST AQ-LIVE EVALUATION</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Eval Time:</b> {ev.get('timestamp', '')[:19].replace('T', ' ')} UTC\n"
            f"• <b>Macro Bias:</b> D1 {diag.get('d1_trend', '?')} | H4 {diag.get('h4_trend', '?')} (CHOP {diag.get('h4_chop14', '?')})\n"
            f"• <b>C5 Micro Guard:</b> <code>{'PASS' if diag.get('h1_micro_guard_passed') else 'BLOCKED'}</code> | Opt4 Window: <code>{diag.get('opt4_blackout_reason', '?')}</code>\n"
            f"• <b>Decision:</b> <code>{ev.get('decision', 'NO_SIGNAL')}</code> ({ev.get('reason_code', '')})\n"
            f"• <b>Candidates ({ev.get('candidate_count', 0)}):</b>\n{cand_str}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱️ <code>{format_dual_time()}</code>"
        )

    async def _build_portfolio_card(self) -> str:
        lines = [
            f"🧬 <b>AQ-LIVE {len(self.strategy.catalog)}-BOT PORTFOLIO ({self.settings.LIVE_PROFILE})</b>",
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        ]
        for s in self.strategy.catalog:
            mgmt = "2.8x Chandelier" if s.get("trail_mode") else ("+1.5R BE" if s.get("be_r") else "Fixed SL/TP")
            lines.append(f"• <code>{s['id']}</code> [{s['tf']}] P={s['priority_rank']} | {mgmt}")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"⏱️ <code>{format_dual_time()}</code>")
        return "\n".join(lines)

    async def _build_ledger_card(self) -> str:
        summary = self.tracker.get_performance_summary()
        recent = self.tracker.get_trade_history(limit=5)
        trade_lines = []
        for t in recent:
            pnl = float(t.get("realized_pnl", 0))
            r_mult = float(t.get("realized_r", 0))
            icon = "🟢" if r_mult > 0 else ("🛡️" if r_mult == 0 else "🔴")
            trade_lines.append(
                f"{icon} <code>{t.get('strat_id', '')}</code> | {t.get('direction')} | {r_mult:+.2f}R (${pnl:+.2f}) | {t.get('exit_reason')}"
            )
        log_block = "\n".join(trade_lines) if trade_lines else "<i>No closed trades recorded yet.</i>"
        return (
            f"📊 <b>AQ-LIVE PERFORMANCE LEDGER</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Total Trades:</b> {summary['total_trades']} | <b>Win Rate:</b> {summary['win_rate_pct']:.1f}%\n"
            f"• <b>Net Result:</b> <code>{summary['net_r']:+.2f}R (${summary['net_pnl']:+,.2f})</code>\n\n"
            f"<b>Recent Closed Trades:</b>\n{log_block}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱️ <code>{format_dual_time()}</code>"
        )
