"""
mt5/client.py
-------------
Low-latency MetaTrader 5 bridge client.
Connects to terminal, fetches multi-timeframe rates, streams live ticks,
and provides seamless simulation fallback when offline.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Optional, Tuple, Dict, Any
import numpy as np
import pandas as pd

from config.settings import Settings, get_settings

logger = logging.getLogger("aqlive.mt5.client")

# Conditionally import MetaTrader5
try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    mt5 = None
    MT5_AVAILABLE = False
    logger.warning("MetaTrader5 python module not installed. Running in simulation mode.")

class MT5Client:
    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.is_connected = False
        self.is_simulated = not MT5_AVAILABLE
        self.account_info: Dict[str, Any] = {}
        self.symbol_info: Dict[str, Any] = {}
        self._detected_offset_sec: int = 0
        self._offset_verified: bool = False
        self._offset_warned: bool = False
        
        # Strictly AQ-Live timeframes (H1/H4 entries + D1 macro context)
        if MT5_AVAILABLE:
            self._tf_map = {
                "H1": mt5.TIMEFRAME_H1,
                "H4": mt5.TIMEFRAME_H4,
                "D1": mt5.TIMEFRAME_D1,
            }
        else:
            self._tf_map = {}

    def connect(self) -> bool:
        """
        Initializes connection to MT5 terminal.
        """
        if not MT5_AVAILABLE or not self.settings.MT5_ENABLED:
            logger.info("⚡ MT5 Bridge running in SIMULATION / DRY-RUN mode.")
            self.is_simulated = True
            self.is_connected = True
            sim_bal = float(getattr(self.settings, "LIVE_ACCOUNT_SIZE", 1000.0))
            self.account_info = {
                "login": 99999999,
                "server": "Demo-Simulation",
                "balance": sim_bal,
                "equity": sim_bal,
                "free_margin": sim_bal,
                "leverage": 100,
                "currency": "USD"
            }
            return True

        # Initialize with optional custom terminal path
        init_kwargs = {}
        if self.settings.MT5_PATH:
            init_kwargs["path"] = self.settings.MT5_PATH
        init_kwargs["timeout"] = 30000

        if not mt5.initialize(**init_kwargs):
            err = mt5.last_error()
            logger.error(f"MT5 initialization failed: {err}. Falling back to simulation mode.")
            self.is_simulated = True
            self.is_connected = False
            return False

        # Optional login if credentials are provided in settings
        if self.settings.MT5_LOGIN > 0 and self.settings.MT5_PASSWORD:
            server = self.settings.MT5_SERVER.strip() if self.settings.MT5_SERVER else ""
            if "=" in server:
                corrected_server = server.replace("=", "-")
                logger.warning(
                    f"⚠️ Detected '=' in MT5_SERVER ('{server}'). Auto-correcting to '{corrected_server}'."
                )
                server = corrected_server

            # Check if MT5 terminal is already logged into this account
            acc = mt5.account_info()
            if acc is not None and acc.login == self.settings.MT5_LOGIN:
                logger.info(
                    f"✅ MT5 terminal is already authorized on account {acc.login} ({acc.server}). Skipping re-login."
                )
            else:
                authorized = mt5.login(
                    login=self.settings.MT5_LOGIN,
                    password=self.settings.MT5_PASSWORD,
                    server=server,
                    timeout=30000
                )
                if not authorized:
                    err = mt5.last_error()
                    logger.error(f"MT5 login failed for user {self.settings.MT5_LOGIN} on server '{server}': {err}")
                    if err and err[0] == -10005:
                        logger.error(
                            "💡 IPC Timeout (-10005) Hint: Verify the MT5 desktop app is running, "
                            "the server name is spelled correctly in .env, and no dialog prompts are blocking MT5."
                        )
                    mt5.shutdown()
                    self.is_simulated = True
                    self.is_connected = False
                    return False

        # Verify and auto-resolve symbol in Market Watch (handles broker suffixes like XAUUSDm, XAUUSD_i, GOLD)
        symbol = self.settings.SYMBOL
        sym_info = mt5.symbol_info(symbol)
        if sym_info is None:
            logger.info(f"Symbol '{symbol}' not found directly. Searching for broker-specific Gold variations...")
            all_symbols = mt5.symbols_get()
            candidates = [s.name for s in all_symbols if s.name.upper().startswith("XAUUSD") or s.name.upper() == "GOLD"]
            if candidates:
                symbol = candidates[0]
                self.settings.SYMBOL = symbol
                logger.info(f"🎯 Auto-resolved Gold symbol to broker format: '{symbol}'")
                mt5.symbol_select(symbol, True)
            else:
                logger.warning(f"Could not find any Gold symbols matching XAUUSD in MT5.")
        else:
            mt5.symbol_select(symbol, True)

        self.is_connected = True
        self.is_simulated = False
        self.refresh_account_info()
        logger.info(f"✅ Connected to MT5 Terminal. Account: {self.account_info.get('login')} | Equity: ${self.account_info.get('equity', 0):,.2f}")
        return True

    def refresh_account_info(self) -> Dict[str, Any]:
        """
        Queries live account equity and balance from MT5 terminal.
        """
        if self.is_simulated or not MT5_AVAILABLE:
            return self.account_info

        acc = mt5.account_info()
        if acc is not None:
            self.account_info = {
                "login": acc.login,
                "server": acc.server,
                "balance": acc.balance,
                "equity": acc.equity,
                "margin": acc.margin,
                "free_margin": acc.margin_free,
                "currency": acc.currency,
                "leverage": acc.leverage
            }
        return self.account_info

    def get_equity(self) -> float:
        self.refresh_account_info()
        default_eq = float(getattr(self.settings, "LIVE_ACCOUNT_SIZE", 1000.0))
        return float(self.account_info.get("equity", default_eq))

    def get_live_tick(self, symbol: Optional[str] = None) -> Tuple[float, float, float]:
        """
        Ultra-low-latency tick fetcher.
        Returns: (bid, ask, spread_usd)
        """
        sym = symbol or self.settings.SYMBOL
        if self.is_simulated or not MT5_AVAILABLE:
            # Fallback simulated price for Gold
            return 2650.00, 2650.25, 0.25

        tick = mt5.symbol_info_tick(sym)
        if tick is None:
            logger.warning(f"Could not fetch live tick for {sym}")
            return 0.0, 0.0, 0.0

        bid = tick.bid
        ask = tick.ask
        spread = ask - bid
        return bid, ask, spread

    def get_server_utc_offset_sec(self, symbol: Optional[str] = None) -> int:
        """
        Returns broker server UTC offset in seconds (e.g., +7200 for UTC+2).
        Uses explicit MT5_SERVER_UTC_OFFSET_HOURS if configured; otherwise auto-detects
        safely during active weekday trading when live ticks match the current hour.
        """
        explicit = getattr(self.settings, "MT5_SERVER_UTC_OFFSET_HOURS", None)
        if explicit is not None:
            return int(round(float(explicit) * 3600))
        if self.is_simulated or not MT5_AVAILABLE:
            return 0

        sym = symbol or self.settings.SYMBOL
        try:
            now_epoch = time.time()
            now_utc = datetime.fromtimestamp(now_epoch, tz=timezone.utc)
            wd, hr = now_utc.weekday(), now_utc.hour
            market_open_window = (wd < 4) or (wd == 4 and hr < 21) or (wd == 6 and hr >= 23)
            if not market_open_window:
                return self._detected_offset_sec

            tick = mt5.symbol_info_tick(sym)
            bar0 = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H1, 0, 1)
            tick_time = int(getattr(tick, "time", 0) or 0) if tick is not None else 0
            if (tick is None or tick_time <= 0) and not self._offset_verified:
                try:
                    mt5.symbol_select(sym, True)
                except Exception:
                    pass
                time.sleep(0.1)
                tick = mt5.symbol_info_tick(sym)
                bar0 = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H1, 0, 1)
                tick_time = int(getattr(tick, "time", 0) or 0) if tick is not None else 0
            if tick is None or tick_time <= 0 or bar0 is None or len(bar0) == 0:
                if (not self._offset_verified) and (not self._offset_warned):
                    self._offset_warned = True
                    logger.warning(
                        f"MT5 server UTC offset pending tick/bar sync (tick_time={tick_time}); "
                        f"holding offset={self._detected_offset_sec}s"
                    )
                return self._detected_offset_sec

            bar0_time = int(bar0[0]["time"])
            if not (-300 <= (tick_time - bar0_time) < 3900):
                return self._detected_offset_sec

            utc_hour_floor = (int(now_epoch) // 3600) * 3600
            cand_offset = int(round((bar0_time - utc_hour_floor) / 1800.0) * 1800)
            if (-12 * 3600 <= cand_offset <= 14 * 3600) and abs(tick_time - (now_epoch + cand_offset)) <= 300.0:
                if (not self._offset_verified) or (cand_offset != self._detected_offset_sec):
                    self._detected_offset_sec = cand_offset
                    self._offset_verified = True
                    self._offset_warned = False
                    logger.info(f"Detected MT5 server UTC offset: {cand_offset / 3600.0:+.1f}h ({cand_offset}s)")
        except Exception as e:
            logger.debug(f"Server UTC offset detection skipped: {e}")

        return self._detected_offset_sec

    def get_rates(
        self,
        timeframe_str: str,
        n_bars: int = 100,
        symbol: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Fetches historical bars from MT5 and formats as a standardized DataFrame.
        """
        sym = symbol or self.settings.SYMBOL

        freq_map = {
            "H1": "1h",
            "H4": "4h",
            "D1": "1D",
        }
        if timeframe_str not in freq_map:
            raise ValueError(f"Unsupported AQ-Live timeframe '{timeframe_str}'. Allowed: H1, H4, D1.")

        delta = pd.Timedelta(freq_map[timeframe_str])

        if self.is_simulated or not MT5_AVAILABLE:
            # Generate clean synthetic closed candles for dry run
            freq = freq_map[timeframe_str]
            now = pd.Timestamp.now(tz="UTC").floor(freq) - delta
            dates = pd.date_range(end=now, periods=n_bars, freq=freq)
            base_px = 2650.0 + np.cumsum(np.random.normal(0, 0.5, n_bars))
            df = pd.DataFrame({
                'time': dates,
                'close_time': dates + delta,
                'open': base_px,
                'high': base_px + np.random.uniform(0.5, 2.0, n_bars),
                'low': base_px - np.random.uniform(0.5, 2.0, n_bars),
                'close': base_px + np.random.normal(0, 0.3, n_bars),
                'tick_volume': np.random.randint(50, 500, n_bars),
                'spread': np.full(n_bars, 25),
                'spread_usd': np.full(n_bars, 0.25),
            })
            return df

        if timeframe_str not in self._tf_map:
            raise ValueError(f"Unsupported AQ-Live MT5 timeframe '{timeframe_str}'. Allowed: H1, H4, D1.")
        tf_const = self._tf_map[timeframe_str]
        # start_pos=1 skips bar 0 (live unclosed forming bar) so index -1 is always strictly closed
        rates = mt5.copy_rates_from_pos(sym, tf_const, 1, n_bars)
        if rates is None or len(rates) == 0:
            logger.error(f"Failed to fetch rates for {sym} {timeframe_str}: {mt5.last_error()}")
            return pd.DataFrame()

        offset_sec = self.get_server_utc_offset_sec(sym)
        df = pd.DataFrame(rates)
        df['time'] = pd.to_datetime(df['time'].astype(np.int64) - offset_sec, unit='s', utc=True)
        df['close_time'] = df['time'] + delta
        sym_info = mt5.symbol_info(sym)
        point = float(getattr(sym_info, "point", 0.01) or 0.01) if sym_info else 0.01
        if 'spread' in df.columns:
            df['spread_usd'] = df['spread'].astype(float) * point
        else:
            df['spread_usd'] = 0.0
        return df

    def get_open_tickets(self, magic: Optional[int] = None) -> Optional[set[int]]:
        """
        Returns set of currently open MT5 position ticket IDs for the managed symbol/magic.
        Returns None if MT5 query failed (so caller does NOT false-reconcile).
        """
        if self.is_simulated or not MT5_AVAILABLE:
            return set()

        sym = self.settings.SYMBOL
        positions = mt5.positions_get(symbol=sym)
        if positions is None:
            # Fallback to query without symbol in case broker symbol casing differs
            positions = mt5.positions_get()

        if positions is None:
            logger.warning(f"mt5.positions_get() returned None ({mt5.last_error()}). Skipping reconciliation.")
            return None

        if magic is not None:
            return {int(p.ticket) for p in positions if getattr(p, 'magic', None) == magic}
        return {int(p.ticket) for p in positions}

    def get_closed_deal_info(self, ticket_id: int) -> Tuple[Optional[float], Optional[float], Optional[str]]:
        """
        Queries MT5 history deals for the position ticket to retrieve total realized PnL
        across all partial and final exit deals, final exit price, and comment.
        Returns: (realized_pnl, exit_price, exit_comment)
        """
        if self.is_simulated or not MT5_AVAILABLE:
            return None, None, None
        try:
            deals = mt5.history_deals_get(position=ticket_id)
            if deals and len(deals) > 0:
                out_deals = [d for d in deals if getattr(d, 'entry', -1) in (1, 2, 3)]
                target_deals = out_deals if out_deals else [deals[-1]]
                realized_pnl = sum(
                    float(d.profit) + float(getattr(d, 'swap', 0.0)) + float(getattr(d, 'commission', 0.0))
                    for d in target_deals
                )
                last_deal = target_deals[-1]
                exit_price = float(last_deal.price)
                comment = str(getattr(last_deal, 'comment', ''))
                return realized_pnl, exit_price, comment
        except Exception as e:
            logger.error(f"Error querying MT5 history deals for ticket #{ticket_id}: {e}")
        return None, None, None

    def shutdown(self) -> None:
        if MT5_AVAILABLE and not self.is_simulated:
            mt5.shutdown()
            self.is_connected = False
            logger.info("MT5 connection closed.")

_client_instance: Optional[MT5Client] = None

def get_mt5_client(settings: Optional[Settings] = None) -> MT5Client:
    global _client_instance
    if _client_instance is None:
        _client_instance = MT5Client(settings=settings)
    elif settings is not None:
        _client_instance.settings = settings
        if not settings.MT5_ENABLED:
            _client_instance.is_simulated = True
    return _client_instance
