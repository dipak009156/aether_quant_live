"""
mt5/executor.py
---------------
Ultra-low-latency order execution engine for MetaTrader 5 (AQ-Live 14-Bot Personal Engine).
Dispatches broker orders with broker-side SL/TP, +1.5R Opt4 BE moves, and H1 Chandelier trailing.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Optional, Tuple, Dict, Any, List

from engine.strategy import TradeSignal
from engine.risk_manager import PositionSize
from mt5.client import MT5Client, get_mt5_client
from config.settings import Settings, get_settings

logger = logging.getLogger("aqlive.executor")

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    mt5 = None
    MT5_AVAILABLE = False

class MT5Executor:
    def __init__(self, client: Optional[MT5Client] = None, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.client = client or get_mt5_client()
        self._sim_ticket_seq = 200000
        self.last_error: str = ""

    def _get_filling_modes(self, symbol: str) -> List[int]:
        """
        Determines supported order filling modes for the symbol in priority order.
        Auto-adapts to broker execution policy (FOK, IOC, or RETURN).
        """
        if not MT5_AVAILABLE:
            return [0]

        sym_info = mt5.symbol_info(symbol) if MT5_AVAILABLE else None
        modes = []
        if sym_info is not None:
            fill_flags = getattr(sym_info, "filling_mode", 0)
            # 1 = SYMBOL_FILLING_FOK
            # 2 = SYMBOL_FILLING_IOC
            if fill_flags & 1:
                modes.append(mt5.ORDER_FILLING_FOK)
            if fill_flags & 2:
                modes.append(mt5.ORDER_FILLING_IOC)
            modes.append(mt5.ORDER_FILLING_RETURN)

        # Fallback list covering all standard MT5 modes if flags unpopulated
        if not modes:
            modes = [mt5.ORDER_FILLING_FOK, mt5.ORDER_FILLING_RETURN, mt5.ORDER_FILLING_IOC]

        return modes

    def execute_signal(
        self,
        signal: TradeSignal,
        sizing: PositionSize
    ) -> Tuple[Optional[int], float]:
        """
        Dispatches a single clean institutional order to MT5 with initial SL and TP attached broker-side.
        Auto-adapts to broker filling mode (FOK / IOC / RETURN) and formats precision.
        Returns: (ticket_id, actual_fill_price)
        """
        # Simulation Mode
        if self.client.is_simulated or not MT5_AVAILABLE:
            self._sim_ticket_seq += 1
            ticket = self._sim_ticket_seq
            self.last_error = ""
            logger.info(
                f"[SIMULATION EXECUTION] Dispatched Order #{ticket} | {signal.strat_id} | "
                f"{signal.direction} {sizing.lots} lots @ {signal.entry_price:.2f} | "
                f"SL: {signal.initial_sl:.2f} | TP: {signal.tp_price:.2f}"
            )
            return ticket, signal.entry_price

        # Real MT5 Execution
        symbol = signal.symbol
        is_buy = (signal.direction == "BUY")
        order_type = mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL

        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            self.last_error = f"Cannot get live tick for {symbol}"
            logger.error(f"{self.last_error}. Order aborted.")
            return None, 0.0

        current_price = tick.ask if is_buy else tick.bid

        # Broker symbol precision & volume specifications
        sym_info = mt5.symbol_info(symbol)
        digits = getattr(sym_info, "digits", 2) if sym_info else 2

        price_val = round(float(current_price), digits)
        if float(signal.stop_dist_usd) > 0.0 and float(signal.tp_r_mult) > 0.0:
            if is_buy:
                sl_val = round(price_val - float(signal.stop_dist_usd), digits)
                tp_val = round(price_val + float(signal.stop_dist_usd) * float(signal.tp_r_mult), digits)
            else:
                sl_val = round(price_val + float(signal.stop_dist_usd), digits)
                tp_val = round(price_val - float(signal.stop_dist_usd) * float(signal.tp_r_mult), digits)
        else:
            sl_val = round(float(signal.initial_sl), digits)
            tp_val = round(float(signal.tp_price), digits)

        vol_min = getattr(sym_info, "volume_min", 0.01) if sym_info else 0.01
        vol_max = getattr(sym_info, "volume_max", 100.0) if sym_info else 100.0
        vol_step = getattr(sym_info, "volume_step", 0.01) if sym_info else 0.01

        raw_lots = float(sizing.lots)
        step_mult = round(raw_lots / vol_step)
        lots_val = round(step_mult * vol_step, 2)
        lots_val = max(vol_min, min(vol_max, lots_val))

        # Clean comment identifying AQ-Live strategy (MT5 limit <= 31 chars, preserves full strat_id)
        comment = f"AQL_{signal.strat_id[:27]}"

        # Candidate filling modes in priority order
        filling_modes = self._get_filling_modes(symbol)
        res = None
        last_retcode = None
        last_comment = None

        for filling_mode in filling_modes:
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": lots_val,
                "type": order_type,
                "price": price_val,
                "sl": sl_val,
                "tp": tp_val,
                "deviation": self.settings.MT5_SLIPPAGE_POINTS,
                "magic": self.settings.MT5_MAGIC,
                "comment": comment,
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling_mode,
            }

            t0 = time.perf_counter()
            res = mt5.order_send(request)
            lat = (time.perf_counter() - t0) * 1000.0

            if res is not None:
                last_retcode = res.retcode
                last_comment = res.comment
                if res.retcode == mt5.TRADE_RETCODE_DONE:
                    ticket_id = res.order
                    fill_price = getattr(res, "price", 0.0) or 0.0
                    if fill_price <= 0.0:
                        fill_price = price_val if price_val > 0.0 else float(signal.entry_price)
                    final_sl, final_tp = sl_val, tp_val
                    tick_eps = 10.0 ** (-digits)
                    if (
                        float(signal.stop_dist_usd) > 0.0
                        and float(signal.tp_r_mult) > 0.0
                        and abs(fill_price - price_val) >= tick_eps
                    ):
                        adj_sl = round(
                            (fill_price - float(signal.stop_dist_usd))
                            if is_buy
                            else (fill_price + float(signal.stop_dist_usd)),
                            digits,
                        )
                        adj_tp = round(
                            (fill_price + float(signal.stop_dist_usd) * float(signal.tp_r_mult))
                            if is_buy
                            else (fill_price - float(signal.stop_dist_usd) * float(signal.tp_r_mult)),
                            digits,
                        )
                        sltp_req = {
                            "action": mt5.TRADE_ACTION_SLTP,
                            "position": ticket_id,
                            "symbol": symbol,
                            "sl": adj_sl,
                            "tp": adj_tp,
                        }
                        sltp_res = mt5.order_send(sltp_req)
                        if sltp_res is not None and sltp_res.retcode == mt5.TRADE_RETCODE_DONE:
                            final_sl, final_tp = adj_sl, adj_tp
                        else:
                            sltp_rc = getattr(sltp_res, "retcode", "NO_RESPONSE")
                            logger.warning(
                                f"Post-fill SL/TP alignment skipped for Ticket #{ticket_id} (retcode={sltp_rc}); "
                                f"kept initial SL={sl_val:.2f}, TP={tp_val:.2f}"
                            )
                    self.last_error = ""
                    logger.info(
                        f"⚡ [ORDER FILLED] Ticket #{ticket_id} | {signal.strat_id} | "
                        f"{signal.direction} {lots_val} lots in {lat:.1f}ms @ {fill_price:.2f} | "
                        f"SL: {final_sl:.2f} | TP: {final_tp:.2f} | Filling: {filling_mode}"
                    )
                    return ticket_id, fill_price
                elif res.retcode == mt5.TRADE_RETCODE_INVALID_FILL:
                    logger.warning(
                        f"Filling mode {filling_mode} rejected with TRADE_RETCODE_INVALID_FILL for {symbol}. "
                        f"Trying next supported filling mode..."
                    )
                    continue
                else:
                    # Non-filling error (e.g. 10027 algo disabled, 10016 invalid stops)
                    break

        retcode = last_retcode if last_retcode is not None else (res.retcode if res else "NO_RESPONSE")
        comment = last_comment if last_comment is not None else (res.comment if res else "Unknown")

        hint = ""
        if retcode == 10027:
            hint = " [ACTION REQUIRED: 'Algo Trading' is OFF in MT5. Click the 'Algo Trading' button on the MT5 top toolbar to turn it GREEN]."
        elif retcode == 10030:
            hint = " [Unsupported filling mode across all attempts. Check symbol execution settings]."
        elif retcode == 10014:
            hint = f" [Invalid volume {lots_val} lots. Broker min: {vol_min}, max: {vol_max}, step: {vol_step}]."
        elif retcode == 10016:
            hint = f" [Invalid stops: SL={sl_val}, TP={tp_val}, Price={price_val}]."
        elif retcode == 10017:
            hint = f" [Trading is disabled for symbol '{symbol}' on account. Check Market Watch trade permissions]."
        elif retcode == 10018:
            hint = " [Market is closed]."

        self.last_error = f"{comment} (retcode={retcode}){hint}"
        logger.error(f"Order send failed for {signal.strat_id}: {self.last_error}")
        return None, 0.0

    def modify_stop_loss(self, ticket_id: int, new_sl: float) -> bool:
        """
        Modifies a position's Stop Loss (e.g. moving stop to Breakeven).
        """
        if self.client.is_simulated or not MT5_AVAILABLE:
            logger.info(f"[SIMULATION] Modified Ticket #{ticket_id} SL to {new_sl:.2f}.")
            return True

        pos = mt5.positions_get(ticket=ticket_id)
        if not pos or len(pos) == 0:
            logger.warning(f"Cannot find open position #{ticket_id} to modify SL.")
            return False

        position = pos[0]
        symbol = position.symbol
        sym_info = mt5.symbol_info(symbol)
        digits = getattr(sym_info, "digits", 2) if sym_info else 2

        sl_val = round(float(new_sl), digits)
        tp_val = round(float(position.tp), digits)

        # If SL is already at or past target breakeven, confirm immediately
        if position.type == mt5.ORDER_TYPE_BUY and position.sl >= sl_val:
            logger.info(f"Ticket #{ticket_id} SL already protected at {position.sl:.2f} >= target {sl_val:.2f}.")
            return True
        elif position.type == mt5.ORDER_TYPE_SELL and position.sl > 0 and position.sl <= sl_val:
            logger.info(f"Ticket #{ticket_id} SL already protected at {position.sl:.2f} <= target {sl_val:.2f}.")
            return True

        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "position": ticket_id,
            "symbol": symbol,
            "sl": sl_val,
            "tp": tp_val
        }

        t0 = time.perf_counter()
        res = mt5.order_send(request)
        lat = (time.perf_counter() - t0) * 1000.0

        if res and res.retcode == mt5.TRADE_RETCODE_DONE:
            logger.info(f"🛡️ [SL MODIFIED] Ticket #{ticket_id} SL updated to {sl_val:.2f} in {lat:.1f}ms.")
            return True
        else:
            comment = res.comment if res else "No response"
            retcode = res.retcode if res else -1
            logger.error(f"Failed to modify SL for Ticket #{ticket_id}: {comment} (retcode={retcode})")
            return False

    def close_ticket_market(self, ticket_id: int, reason: str = "MANUAL_CLOSE") -> Tuple[bool, float]:
        """
        Closes an open position at current market price with multi-mode filling fallback.
        """
        if self.client.is_simulated or not MT5_AVAILABLE:
            logger.info(f"[SIMULATION] Closed Ticket #{ticket_id} at market ({reason}).")
            return True, 0.0

        pos = mt5.positions_get(ticket=ticket_id)
        if not pos or len(pos) == 0:
            logger.warning(f"Position #{ticket_id} already closed or not found.")
            return True, 0.0

        position = pos[0]
        symbol = position.symbol
        volume = position.volume
        is_buy = (position.type == mt5.ORDER_TYPE_BUY)
        close_order_type = mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY

        tick = mt5.symbol_info_tick(symbol)
        if not tick:
            return False, 0.0

        sym_info = mt5.symbol_info(symbol)
        digits = getattr(sym_info, "digits", 2) if sym_info else 2
        price = round(float(tick.bid if is_buy else tick.ask), digits)

        filling_modes = self._get_filling_modes(symbol)
        res = None

        for filling_mode in filling_modes:
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "position": ticket_id,
                "symbol": symbol,
                "volume": volume,
                "type": close_order_type,
                "price": price,
                "deviation": self.settings.MT5_SLIPPAGE_POINTS,
                "magic": self.settings.MT5_MAGIC,
                "comment": f"CLOSE_{reason[:10]}",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling_mode,
            }

            res = mt5.order_send(request)
            if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                logger.info(f"Closed Ticket #{ticket_id} @ {res.price:.2f} ({reason}).")
                return True, res.price
            elif res and res.retcode == mt5.TRADE_RETCODE_INVALID_FILL:
                continue
            else:
                break

        comment = res.comment if res else "Unknown"
        logger.error(f"Failed to close Ticket #{ticket_id}: {comment}")
        return False, 0.0

    # Alias for convenience
    close_position_market = close_ticket_market
