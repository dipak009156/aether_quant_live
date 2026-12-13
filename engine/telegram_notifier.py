"""
engine/telegram_notifier.py
---------------------------
Asynchronous Telegram alert service & Mobile Cockpit for Aether Quant AQ-Live:
  1. Engine startup & Daily 08:00 IST morning status cards
  2. Trade executed cards (Opt4 +1.5R BE vs C5 Fixed vs HYD5_CHAND 2.8x ATR Trail)
  3. Break-Even armed cards (+1.5R Opt4 protection)
  4. Trade conclusion cards
  5. Interactive commands (/status, /positions, /eval, /portfolio, /ledger, /help)
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import ssl
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request

from config.settings import Settings, get_settings

logger = logging.getLogger("aqlive.telegram")


def format_dual_time(dt: Optional[datetime] = None) -> str:
    now_utc = dt or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    ist = now_utc + timedelta(hours=5, minutes=30)
    return f"{ist.strftime('%H:%M IST')} / {now_utc.strftime('%H:%M UTC')}"


def ist_from_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt + timedelta(hours=5, minutes=30)


def fmt_ist(dt: Optional[datetime]) -> str:
    if dt is None:
        return "—"
    return ist_from_utc(dt).strftime("%d %b %H:%M IST")


class TelegramNotifier:
    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.enabled = bool(
            self.settings.TELEGRAM_ENABLED and self.settings.TELEGRAM_BOT_TOKEN and self.settings.TELEGRAM_CHAT_ID
        )
        self.token = self.settings.TELEGRAM_BOT_TOKEN
        self.chat_id = self.settings.TELEGRAM_CHAT_ID
        self.api_url = f"https://api.telegram.org/bot{self.token}/sendMessage" if self.token else ""

    def is_enabled(self) -> bool:
        return self.enabled

    async def send_message(self, text: str) -> bool:
        if not self.enabled:
            return False

        def _post() -> bool:
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE
            is_html = ("<b" in text or "<code" in text or "<i" in text or "<pre" in text or "<a" in text)
            parse_mode = "HTML" if is_html else "Markdown"

            try:
                payload = {
                    "chat_id": self.chat_id,
                    "text": text,
                    "parse_mode": parse_mode,
                    "disable_web_page_preview": True,
                }
                data = json.dumps(payload).encode("utf-8")
                req = urllib.request.Request(self.api_url, data=data, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=5, context=ssl_ctx) as resp:
                    return resp.status == 200
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="ignore")
                if "can't parse entities" in err_body or e.code == 400:
                    try:
                        fb_data = json.dumps({
                            "chat_id": self.chat_id,
                            "text": text,
                            "disable_web_page_preview": True,
                        }).encode("utf-8")
                        fb_req = urllib.request.Request(self.api_url, data=fb_data, headers={"Content-Type": "application/json"})
                        with urllib.request.urlopen(fb_req, timeout=5, context=ssl_ctx) as fb_resp:
                            if fb_resp.status == 200:
                                return True
                    except Exception as fb_err:
                        logger.error(f"Telegram plain-text fallback error: {fb_err}")
                logger.error(f"Telegram HTTP Error {e.code}: {err_body}")
                return False
            except Exception as e:
                logger.error(f"Telegram send failed: {e}")
                return False

        return await asyncio.to_thread(_post)

    def _post_sync(self, text: str) -> bool:
        if not self.enabled:
            return False
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        is_html = ("<b" in text or "<code" in text or "<i" in text or "<pre" in text or "<a" in text)
        try:
            payload = {
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "HTML" if is_html else "Markdown",
                "disable_web_page_preview": True,
            }
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(self.api_url, data=data, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5, context=ssl_ctx) as resp:
                return resp.status == 200
        except Exception as e:
            logger.debug(f"Sync Telegram delivery failed: {e}")
            return False

    def send_message_fire_and_forget(self, text: str):
        if not self.enabled:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.send_message(text))
        except RuntimeError:
            import threading
            threading.Thread(target=self._post_sync, args=(text,), daemon=True).start()

    send_message_sync = send_message_fire_and_forget

    def build_morning_status_card(
        self,
        equity: Optional[float] = None,
        balance: Optional[float] = None,
        account: Optional[Dict[str, Any]] = None,
        open_positions_count: int = 0,
        active_positions_count: Optional[int] = None,
        active_positions: Optional[List[Any]] = None,
        total_closed_trades: int = 0,
        win_rate_pct: float = 0.0,
        net_r: float = 0.0,
        mt5_connected: bool = False,
        is_simulated: bool = True,
        consec_losses: int = 0,
        is_startup: bool = False,
        **kwargs,
    ) -> str:
        _ = active_positions, consec_losses, kwargs
        acc = account or {}
        eq = float(equity if equity is not None else acc.get("equity", self.settings.LIVE_ACCOUNT_SIZE))
        bal = float(balance if balance is not None else acc.get("balance", eq))
        open_cnt = int(active_positions_count if active_positions_count is not None else open_positions_count)
        conn_mode = "SIMULATED" if is_simulated else ("LIVE MT5 CONNECTED" if mt5_connected else "MT5 OFFLINE")
        next_risk_usd = eq * (self.settings.LIVE_RISK_PCT / 100.0)
        title = "🚀 <b>AETHER QUANT AQ-LIVE // 14-BOT ONLINE</b>" if is_startup else "🌅 <b>AETHER QUANT AQ-LIVE // MORNING BRIEF</b>"

        return (
            f"{title}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Bridge:</b> <code>{conn_mode}</code>\n"
            f"• <b>Equity:</b> <code>${eq:,.2f}</code> | <b>Balance:</b> <code>${bal:,.2f}</code>\n"
            f"• <b>Next Trade Risk:</b> <code>{self.settings.LIVE_RISK_PCT:.2f}% (${next_risk_usd:,.2f})</code>\n"
            f"• <b>Active Positions:</b> <code>{open_cnt}/{self.settings.MAX_OPEN_POSITIONS}</code> "
            f"(Max {self.settings.MAX_SAME_DIR_POSITIONS}/dir, Hedging ON)\n\n"
            f"⚙️ <b>AQ-LIVE 14-BOT CONFIGURATION</b>\n"
            f"• <b>Profile:</b> <code>{self.settings.LIVE_PROFILE}</code>\n"
            f"• <b>Portfolio:</b> 4 Opt4 Funded-Shield + 10 Hydrogen C5\n"
            f"• <b>Exits:</b> Opt4/S160 +1.5R BE | S076-V01 +1.25R BE | Opt4 1.25x TP | HYD5_CHAND 2.8x Trail | C5 Fixed\n\n"
            f"📈 <b>PERFORMANCE</b>\n"
            f"• <b>Closed Trades:</b> {total_closed_trades} | <b>WR:</b> {win_rate_pct:.1f}% | <b>Net:</b> {net_r:+.2f}R\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💡 <i>Commands: /status, /positions, /eval, /portfolio, /ledger, /help</i>\n"
            f"⏱️ <code>{format_dual_time()}</code>"
        )

    def notify_morning_status_now(self, **kwargs):
        self.send_message_fire_and_forget(self.build_morning_status_card(**kwargs))

    def build_order_opened_card(self, signal: Any, sizing: Any, ticket_id: int, fill_price: float) -> str:
        stop_dist = float(getattr(signal, "stop_dist_usd", 0.0) or 0.0)
        be_r = getattr(signal, "be_excursion_r", None)
        trail_mode = getattr(signal, "trail_mode", None)
        if be_r is not None:
            mgmt_line = f"Opt4 Shield BE @ +{float(be_r):.1f}R (${signal.break_even_price:,.2f})"
        elif trail_mode == "H1_CHANDELIER":
            mgmt_line = f"H1 Close Chandelier {getattr(signal, 'trail_atr_mult', 2.8):.1f}x ATR"
        else:
            mgmt_line = "Native Fixed SL/TP (No BE Move)"

        return (
            f"⚡ <b>AQ-LIVE ORDER EXECUTED</b> #{ticket_id}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Strategy:</b> <code>{signal.strat_id}</code> ({signal.tf})\n"
            f"• <b>Action:</b> <b>{signal.direction} {sizing.lots:.2f}L</b> @ <code>${fill_price:,.2f}</code>\n"
            f"• <b>SL:</b> <code>${signal.initial_sl:,.2f}</code> (${stop_dist:.2f}) | <b>TP:</b> <code>${signal.tp_price:,.2f}</code>\n"
            f"• <b>Risk:</b> <code>${sizing.dollar_risk:,.2f}</code> (rscale={getattr(sizing, 'rscale', 1.0):.2f})\n"
            f"• <b>Exit Rule:</b> {mgmt_line}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱️ <code>{format_dual_time()}</code>"
        )

    def notify_order_opened_now(self, signal: Any, sizing: Any, ticket_id: int, fill_price: float):
        self.send_message_fire_and_forget(self.build_order_opened_card(signal, sizing, ticket_id, fill_price))

    def build_break_even_armed_card(self, pos: Any, ticket_id: int) -> str:
        return (
            f"🛡️ <b>OPT4 BREAKEVEN ARMED</b> #{ticket_id}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Strategy:</b> <code>{pos.strat_id}</code> ({pos.direction})\n"
            f"• <b>SL Moved:</b> <code>${pos.initial_sl:,.2f}</code> → <code>${pos.break_even_price:,.2f}</code> (+${self.settings.BE_BUFFER_USD:.2f})\n"
            f"• <b>Target TP:</b> <code>${pos.tp_price:,.2f}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱️ <code>{format_dual_time()}</code>"
        )

    def notify_break_even_armed_now(self, pos: Any, ticket_id: int):
        self.send_message_fire_and_forget(self.build_break_even_armed_card(pos, ticket_id))

    def build_trade_concluded_card(
        self,
        pos: Any,
        ticket_id: int,
        exit_p: float,
        exit_reason: str,
        realized_r: float,
        realized_pnl: float,
        consec_losses: int = 0,
        remaining_positions: int = 0,
    ) -> str:
        _ = consec_losses
        badge = "🟢 PROFIT" if realized_pnl > 0 else ("🛡️ BE SHIELD" if exit_reason == "BE" else "🔴 LOSS")
        return (
            f"{badge} // <b>TRADE CLOSED #{ticket_id}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Strategy:</b> <code>{pos.strat_id}</code> ({pos.direction} {pos.lots:.2f}L)\n"
            f"• <b>Price:</b> <code>${pos.entry_price:,.2f}</code> → <code>${exit_p:,.2f}</code> ({exit_reason})\n"
            f"• <b>Realized:</b> <code>${realized_pnl:+,.2f}</code> (<code>{realized_r:+.2f}R</code>)\n"
            f"• <b>Open Remaining:</b> <code>{remaining_positions}/{self.settings.MAX_OPEN_POSITIONS}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱️ <code>{format_dual_time()}</code>"
        )

    def notify_trade_concluded_now(self, **kwargs):
        self.send_message_fire_and_forget(self.build_trade_concluded_card(**kwargs))

    def get_updates(self, offset: Optional[int] = None, timeout: int = 2) -> List[Dict[str, Any]]:
        if not self.enabled:
            return []
        try:
            url = f"https://api.telegram.org/bot{self.token}/getUpdates?timeout={timeout}"
            if offset is not None:
                url += f"&offset={offset}"
            req = urllib.request.Request(url, headers={"Content-Type": "application/json"})
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE
            with urllib.request.urlopen(req, timeout=timeout + 5, context=ssl_ctx) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return data.get("result", [])
        except Exception as e:
            logger.debug(f"Error checking Telegram updates: {e}")
        return []

    async def get_updates_async(self, offset: Optional[int] = None, timeout: int = 2) -> List[Dict[str, Any]]:
        return await asyncio.to_thread(self.get_updates, offset, timeout)


_global_notifier: Optional[TelegramNotifier] = None


def get_telegram_notifier(settings: Optional[Settings] = None) -> TelegramNotifier:
    global _global_notifier
    if settings is not None:
        return TelegramNotifier(settings=settings)
    if _global_notifier is None:
        _global_notifier = TelegramNotifier()
    return _global_notifier
