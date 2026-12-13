"""
engine/strategy.py
------------------
Authoritative AQ-Live 14-Bot Strategy Engine (`aether_quant_live`):
  - Group A (4 bots): AQ42 Opt4 Funded-Shield (`T2_08`, `T3_11`, `T4_01`, `M9_B5`)
      with Funded blackout windows, D1/H4/CHOP filters, +1.5R BE & 1.25x TP scale.
  - Group B (10 bots): Hydrogen C5 Growth (`AETH_NR7_D1H4`, `H_C_HGB`, `S054`, `HYD3_H4_OTF`,
      `HYD5_CHAND_D1H4`, `HYD5_S058_D1H4`, `HYD5_BRT_LONG_LDN`, `HYD5_S006_D1H4_TP3`, `S160`, `S076-V01`)
      with D1/H4 Macro Gate, Micro Guard, ML rscale, H4 OTF, H1 Chandelier,
      S160 19:00 UTC Closing Drift (+1.5R BE), and S076-V01 Connors RSI(2) Pullback (+1.25R BE).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo
import logging

import joblib
import numpy as np
import pandas as pd

from config.settings import Settings, get_settings
from engine.catalog import (
    AQ_LIVE_OPT4_IDS,
    AQ_LIVE_STRATEGY_IDS,
    get_aqlive_definitions,
    get_priority_rank,
)
from engine.indicators import (
    adx_batch,
    align_htf_d1_onto_ltf,
    bollinger_bands,
    calc_ema,
    causal_choppiness,
    causal_confirmed_pivots,
    causal_donchian_prev,
    edge_trigger,
    ema_batch,
    kama_batch,
    macd_batch,
    sma_batch,
    wilder_atr_batch,
    wilder_rsi_batch,
)

logger = logging.getLogger("aether.strategy")

NY_TZ = ZoneInfo("America/New_York")
OPT4_BLACKOUT_HOURS_UTC = {8, 9, 10, 22}
_NEWS_EVENTS_ET = [(8, 30), (10, 0), (14, 0)]
_HC_HGB_MODEL_CACHE: Dict[str, Any] = {}


def is_funded_news_blackout_5m(ts_utc: datetime) -> bool:
    """Opt4 shield: blocks +/- 5 minutes ET around US macro windows (08:30, 10:00, 14:00 ET)."""
    et_dt = ts_utc.astimezone(NY_TZ)
    mins_day = et_dt.hour * 60 + et_dt.minute
    for h, m in _NEWS_EVENTS_ET:
        ev_mins = h * 60 + m
        if abs(mins_day - ev_mins) <= 5:
            return True
    return False


def get_opt4_blackout_reason(eval_dt_utc: datetime, wed_ny_blackout: bool = True) -> Optional[str]:
    """Returns Opt4 Funded-Shield time blackout reason if active, else None."""
    if eval_dt_utc.tzinfo is None:
        eval_dt_utc = eval_dt_utc.replace(tzinfo=timezone.utc)
    else:
        eval_dt_utc = eval_dt_utc.astimezone(timezone.utc)

    if eval_dt_utc.hour in OPT4_BLACKOUT_HOURS_UTC:
        return f"OPT4_BLACKOUT_HOUR_{eval_dt_utc.hour:02d}_UTC"
    if eval_dt_utc.weekday() == 4 and eval_dt_utc.hour >= 16:
        return "OPT4_FRIDAY_LATE_CUTOFF"
    if wed_ny_blackout and eval_dt_utc.weekday() == 2 and 12 <= eval_dt_utc.hour <= 19:
        return "OPT4_WED_NY_BLACKOUT"
    if is_funded_news_blackout_5m(eval_dt_utc):
        return "OPT4_US_NEWS_BLACKOUT_5M"
    return None


@dataclass
class TradeSignal:
    strat_id: str
    strat_name: str
    tf: str
    symbol: str
    direction: str          # "BUY" | "SELL"
    entry_price: float
    initial_sl: float
    tp_price: float
    break_even_price: float
    stop_dist_usd: float
    sl_atr_mult: float
    tp_r_mult: float
    is_priority_9: bool
    signal_time: datetime
    be_excursion_r: Optional[float] = 1.5
    priority_rank: int = 1
    rscale: float = 1.0
    trail_mode: Optional[str] = None
    trail_atr_mult: Optional[float] = None
    ml_prob: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


def get_active_strategy_ids(settings: Optional[Settings] = None) -> set[str]:
    _ = settings
    return set(AQ_LIVE_STRATEGY_IDS)


def _load_hc_hgb_model(model_path: Path) -> Optional[Any]:
    key = str(model_path.resolve())
    if key in _HC_HGB_MODEL_CACHE:
        return _HC_HGB_MODEL_CACHE[key]
    if not model_path.exists():
        logger.error(f"Frozen H_C_HGB artifact not found at {model_path}")
        return None
    try:
        clf = joblib.load(model_path)
        _HC_HGB_MODEL_CACHE[key] = clf
        return clf
    except Exception as e:
        logger.error(f"Failed loading H_C_HGB artifact {model_path}: {e}")
        return None


class StrategyEngine:
    """Evaluates all 14 locked AQ-Live strategies strictly on closed H1/H4/D1 bars."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.opt4_ids = tuple(AQ_LIVE_OPT4_IDS)
        self.active_ids = AQ_LIVE_STRATEGY_IDS
        self.catalog = get_aqlive_definitions(self.settings.LIVE_PROFILE)
        self.last_h4_atr14: float = 0.0
        self.last_h1_atr14_wilder: float = 0.0

    # --------------------------------------------------------------------------
    # Group A: AQ42 Opt4 Funded-Shield Evaluators
    # --------------------------------------------------------------------------

    @staticmethod
    def _eval_opt4_raw_signals(s_name: str, ind: dict) -> Tuple[np.ndarray, np.ndarray]:
        H = ind["H"]
        C = ind["C"]
        N = len(C)
        EMA200 = ind["EMA200"]
        CHOP = ind["CHOP14"]
        BB_UP = ind["BB_UPPER"]
        BB_LO = ind["BB_LOWER"]
        SQUEEZE = ind["SQUEEZE"]
        MACD_H = ind["MACD_HIST"]
        RNG = ind["RNG"]

        long_sigs = np.zeros(N, dtype=bool)
        short_sigs = np.zeros(N, dtype=bool)

        if s_name == "F2_MACD_Hist_Acceleration":
            for i in range(2, N):
                if MACD_H[i] > 0 and MACD_H[i] > MACD_H[i - 1] and MACD_H[i - 1] > MACD_H[i - 2] and C[i] > EMA200[i]:
                    long_sigs[i] = True
                elif MACD_H[i] < 0 and MACD_H[i] < MACD_H[i - 1] and MACD_H[i - 1] < MACD_H[i - 2] and C[i] < EMA200[i]:
                    short_sigs[i] = True
        elif s_name == "NR7_Squeeze_Classic":
            for i in range(6, N):
                rng_i = RNG[i]
                if all(rng_i < RNG[j] for j in range(i - 6, i)):
                    if C[i] > EMA200[i] and MACD_H[i] > 0 and CHOP[i] < 61.8:
                        long_sigs[i] = True
                    elif C[i] < EMA200[i] and MACD_H[i] < 0 and CHOP[i] < 61.8:
                        short_sigs[i] = True
        elif s_name == "M9_B5_Bollinger_Squeeze":
            for i in range(1, N):
                if SQUEEZE[i - 1]:
                    if C[i] > BB_UP[i] and C[i] > EMA200[i]:
                        long_sigs[i] = True
                    elif C[i] < BB_LO[i] and C[i] < EMA200[i]:
                        short_sigs[i] = True

        if N > 0:
            long_sigs[0] = False
            short_sigs[0] = False
        _ = H
        return long_sigs, short_sigs

    @staticmethod
    def _extract_macro_context(mtf_features: Dict[str, dict]) -> Dict[str, Any]:
        h4 = mtf_features.get("H4")
        d1 = mtf_features.get("D1")

        h4_valid = h4 is not None and len(h4.get("C", [])) > 0
        h4_bull = h4_bear = h4_full_bull = h4_full_bear = False
        h4_chop: Optional[float] = None
        h4_close: Optional[float] = None
        h4_ema50: Optional[float] = None

        if h4_valid:
            h4_close = float(h4["C"][-1])
            h4_ema50 = float(h4["EMA50"][-1])
            h4_ema200 = float(h4["EMA200"][-1])
            h4_bull = h4_close > h4_ema50
            h4_bear = h4_close < h4_ema50
            slope_up = bool(h4["EMA50"][-1] > h4["EMA50"][-4]) if len(h4["EMA50"]) >= 4 else True
            slope_dn = bool(h4["EMA50"][-1] < h4["EMA50"][-4]) if len(h4["EMA50"]) >= 4 else True
            h4_full_bull = (h4_ema50 > h4_ema200) and slope_up
            h4_full_bear = (h4_ema50 < h4_ema200) and slope_dn
            if len(h4.get("CHOP14", [])) > 0:
                h4_chop = float(h4["CHOP14"][-1])

        d1_valid = d1 is not None and len(d1.get("C", [])) >= 22
        d1_bull = d1_bear = False
        d1_ema8: Optional[float] = None
        d1_ema21: Optional[float] = None
        if d1_valid:
            d1_ema8 = float(d1["EMA8"][-1]) if "EMA8" in d1 else float(calc_ema(d1["C"], 8)[-1])
            d1_ema21 = float(d1["EMA21"][-1])
            d1_bull = d1_ema8 > d1_ema21
            d1_bear = d1_ema8 < d1_ema21

        return {
            "h4_valid": h4_valid,
            "h4_bull": h4_bull,
            "h4_bear": h4_bear,
            "h4_full_bull": h4_full_bull,
            "h4_full_bear": h4_full_bear,
            "h4_chop": h4_chop,
            "h4_close": h4_close,
            "h4_ema50": h4_ema50,
            "d1_valid": d1_valid,
            "d1_bull": d1_bull,
            "d1_bear": d1_bear,
            "d1_ema8": d1_ema8,
            "d1_ema21": d1_ema21,
        }

    def _passes_opt4_filters(
        self,
        s_id: str,
        is_long: bool,
        ind: dict,
        macro: Dict[str, Any],
        eval_dt_utc: datetime,
    ) -> Tuple[bool, str]:
        wed_ny = bool(getattr(self.settings, "OPT4_WED_NY_BLACKOUT", True))
        blackout = get_opt4_blackout_reason(eval_dt_utc, wed_ny_blackout=wed_ny)
        if blackout:
            return False, blackout

        if not macro["d1_valid"]:
            return False, "D1_FEED_UNAVAILABLE"
        if is_long and not macro["d1_bull"]:
            return False, "D1_EMA8_BELOW_EMA21"
        if (not is_long) and not macro["d1_bear"]:
            return False, "D1_EMA8_ABOVE_EMA21"

        if s_id == "M9_B5_Bollinger_Squeeze_H1":
            return True, "PASS"

        if s_id == "T2_08_F2_MACD_H1_H4":
            if (is_long and not macro["h4_bull"]) or ((not is_long) and not macro["h4_bear"]):
                return False, "H4_EMA50_MISALIGNED"
            h_v, l_v, c_v = float(ind["H"][-1]), float(ind["L"][-1]), float(ind["C"][-1])
            rng_v = max(0.01, h_v - l_v)
            close_pos = ((c_v - l_v) / rng_v) if is_long else ((h_v - c_v) / rng_v)
            if close_pos < 0.50:
                return False, "T2_08_CLOSE_POS_LT_0.50"

        if s_id == "T4_01_NR7_Squeeze_Classic":
            if not macro["h4_valid"]:
                return False, "H4_FEED_UNAVAILABLE"
            if is_long and not (macro["h4_bull"] and macro["h4_full_bull"]):
                return False, "H4_FULL_ALIGN_BEARISH"
            if (not is_long) and not (macro["h4_bear"] and macro["h4_full_bear"]):
                return False, "H4_FULL_ALIGN_BULLISH"

        h1_chop = float(ind["CHOP14"][-1])
        if h1_chop > 55.0:
            return False, f"H1_CHOP_GT_55 ({h1_chop:.1f})"

        h1_atr = ind["ATR14"]
        win_atr = h1_atr[-50:] if len(h1_atr) >= 10 else h1_atr
        med_atr = float(np.median(win_atr)) if len(win_atr) > 0 else float(h1_atr[-1])
        atr_exp = float(h1_atr[-1]) / max(med_atr, 0.1)
        if atr_exp > 1.5:
            return False, f"ATR_EXPANSION_GT_1.5X ({atr_exp:.2f}x)"

        h_v, l_v, c_v = float(ind["H"][-1]), float(ind["L"][-1]), float(ind["C"][-1])
        atr_v = max(0.01, float(h1_atr[-1]))
        rng_v = max(0.01, h_v - l_v)
        if (rng_v / atr_v) > 2.0:
            return False, "CANDLE_SPIKE_GT_2ATR"
        close_pos = ((c_v - l_v) / rng_v) if is_long else ((h_v - c_v) / rng_v)
        if close_pos < 0.55:
            return False, f"WEAK_CLOSE_POS ({close_pos:.2f}<0.55)"

        if s_id in ("T2_08_F2_MACD_H1_H4", "T3_11_F2_MACD_H1_Solo"):
            if macro["h4_chop"] is None:
                return False, "H4_FEED_UNAVAILABLE"
            if macro["h4_chop"] > 55.0:
                return False, f"H4_CHOP_GT_55 ({macro['h4_chop']:.1f})"
            if h1_chop > 52.0:
                return False, f"H1_CHOP_GT_52 ({h1_chop:.1f})"
            macd_h = ind["MACD_HIST"]
            streak = 0
            k = len(macd_h) - 1
            while k >= 1:
                if is_long and macd_h[k] > 0.0 and macd_h[k] > macd_h[k - 1]:
                    streak += 1
                    k -= 1
                elif (not is_long) and macd_h[k] < 0.0 and macd_h[k] < macd_h[k - 1]:
                    streak += 1
                    k -= 1
                else:
                    break
            if streak < 2 or streak > 3:
                return False, f"MACD_STREAK_OUT_OF_RANGE ({streak})"

        return True, "PASS"

    @staticmethod
    def _consec_same_color_bars(h1: dict) -> Tuple[int, int]:
        """Counts trailing consecutive bullish/bearish closed H1 candles causally up to [-1]."""
        o_arr = np.asarray(h1.get("O", ()), dtype=np.float64)
        c_arr = np.asarray(h1.get("C", ()), dtype=np.float64)
        n = min(len(o_arr), len(c_arr))
        if n <= 0:
            return 0, 0
        bull = 0
        for i in range(n - 1, -1, -1):
            if np.isfinite(c_arr[i]) and np.isfinite(o_arr[i]) and c_arr[i] > o_arr[i]:
                bull += 1
            else:
                break
        bear = 0
        for i in range(n - 1, -1, -1):
            if np.isfinite(c_arr[i]) and np.isfinite(o_arr[i]) and c_arr[i] < o_arr[i]:
                bear += 1
            else:
                break
        return bull, bear

    def _live_hygiene_block_reason(
        self,
        direction: str,
        h1: dict,
        eval_dt_utc: datetime,
    ) -> Optional[str]:
        """Causal C3_DH02_S5 hygiene guard: block 02:00 UTC bar open and >=5 same-color candle chases."""
        dead_hrs = {int(h) for h in getattr(self.settings, "LIVE_DEAD_OPEN_HOURS_UTC", (2,))}
        if dead_hrs:
            open_hr = int((eval_dt_utc - timedelta(hours=1)).hour)
            if open_hr in dead_hrs:
                return f"LIVE_DEAD_OPEN_HOUR_{open_hr:02d}_UTC"

        max_consec = int(getattr(self.settings, "LIVE_MAX_CONSEC_SAME_COLOR", 5) or 0)
        if max_consec > 0:
            consec_bull, consec_bear = self._consec_same_color_bars(h1)
            consec = consec_bull if str(direction).upper() == "BUY" else consec_bear
            if consec >= max_consec:
                return f"ANTI_CHASE_STREAK_{consec}_GE_{max_consec}"
        return None

    # --------------------------------------------------------------------------
    # Group B: 10 Hydrogen C5 Evaluators
    # --------------------------------------------------------------------------

    @staticmethod
    def _apply_d1_h4_gate_arrays(
        raw_side: np.ndarray,
        htf_close: np.ndarray,
        htf_ema50: np.ndarray,
        d1_ema8: np.ndarray,
        d1_ema21: np.ndarray,
    ) -> np.ndarray:
        bull = np.nan_to_num((htf_close > htf_ema50), nan=False) & np.nan_to_num((d1_ema8 > d1_ema21), nan=False)
        bear = np.nan_to_num((htf_close < htf_ema50), nan=False) & np.nan_to_num((d1_ema8 < d1_ema21), nan=False)
        return np.where((raw_side == 1) & bull, 1, np.where((raw_side == -1) & bear, -1, 0)).astype(np.int64)

    @staticmethod
    def _eval_micro_guard_array(
        spread_arr: np.ndarray,
        atr_arr: np.ndarray,
        chop_arr: np.ndarray,
        max_spread: float = 0.35,
        max_sp_atr: float = 0.06,
        max_chop: float = 58.0,
    ) -> Tuple[np.ndarray, float, float]:
        atr_safe = np.where(np.isfinite(atr_arr) & (atr_arr > 0.0), atr_arr, np.nan)
        sp_ratio = spread_arr / atr_safe
        ok = (
            np.isfinite(atr_safe)
            & np.isfinite(chop_arr)
            & (spread_arr <= max_spread)
            & (sp_ratio <= max_sp_atr)
            & (chop_arr < max_chop)
        )
        last_chop = float(chop_arr[-1]) if len(chop_arr) > 0 and np.isfinite(chop_arr[-1]) else 50.0
        last_sp_ratio = float(sp_ratio[-1]) if len(sp_ratio) > 0 and np.isfinite(sp_ratio[-1]) else 0.0
        return ok, last_chop, last_sp_ratio

    def _build_hydrogen_signals(
        self,
        mtf_features: Dict[str, dict],
        current_spread: float,
    ) -> Tuple[List[TradeSignal], Dict[str, Any]]:
        """Evaluates all 10 Hydrogen C5 strategies cleanly matching Trading_Research_Lab."""
        h1 = mtf_features["H1"]
        h4 = mtf_features.get("H4")
        d1 = mtf_features.get("D1")

        o1 = pd.Series(h1["O"].astype(np.float64))
        h1_s = pd.Series(h1["H"].astype(np.float64))
        l1_s = pd.Series(h1["L"].astype(np.float64))
        c1_s = pd.Series(h1["C"].astype(np.float64))
        o1_a = h1["O"].astype(np.float64)
        c1_a = h1["C"].astype(np.float64)
        h1_a = h1["H"].astype(np.float64)
        l1_a = h1["L"].astype(np.float64)
        n1 = len(c1_a)

        h1_times = pd.to_datetime(h1["times"], utc=True)
        h1_close_times = pd.to_datetime(h1.get("close_times", h1["times"]), utc=True)
        latest_h1_open = h1_times.iloc[-1].to_pydatetime()

        sp1_arr = h1.get("SPREAD")
        if sp1_arr is not None and len(sp1_arr) == n1 and float(np.max(sp1_arr)) > 0.0:
            sp1 = np.asarray(sp1_arr, dtype=np.float64).copy()
            if current_spread > 0.0:
                sp1[-1] = float(current_spread)
        else:
            sp1 = np.full(n1, float(current_spread), dtype=np.float64)

        atr_h1 = wilder_atr_batch(h1_s, l1_s, c1_s, 14)
        atr_h1_a = atr_h1.to_numpy(dtype=np.float64)
        self.last_h1_atr14_wilder = float(atr_h1_a[-1]) if n1 > 0 and np.isfinite(atr_h1_a[-1]) else 0.0
        chop_h1 = causal_choppiness(h1_s, l1_s, c1_s, 14).to_numpy(dtype=np.float64)
        guard_h1, last_h1_chop, last_h1_sp_atr = self._eval_micro_guard_array(
            sp1, atr_h1_a, chop_h1, max_spread=float(self.settings.MAX_SPREAD_USD)
        )

        # Causal HTF + D1 alignment on H1 close clock
        if h4 is not None and len(h4.get("C", [])) > 0:
            h4_open_t = pd.to_datetime(h4["times"], utc=True)
            h4_close_t = pd.to_datetime(h4.get("close_times", h4["times"]), utc=True)
            htf_c, htf_e50, d1_e8, d1_e21 = align_htf_d1_onto_ltf(
                ltf_avail=pd.DatetimeIndex(h1_close_times),
                h4_close_ts=pd.DatetimeIndex(h4_close_t),
                h4_open=h4["O"].astype(np.float64),
                h4_high=h4["H"].astype(np.float64),
                h4_low=h4["L"].astype(np.float64),
                h4_close=h4["C"].astype(np.float64),
                h4_open_ts=pd.DatetimeIndex(h4_open_t),
                d1_ind=d1,
            )
        else:
            htf_c = np.full(n1, np.nan)
            htf_e50 = np.full(n1, np.nan)
            d1_e8 = np.full(n1, np.nan)
            d1_e21 = np.full(n1, np.nan)

        gate = lambda raw_arr: self._apply_d1_h4_gate_arrays(raw_arr, htf_c, htf_e50, d1_e8, d1_e21)

        # Precompute shared H1 indicators for C5 bots
        e50 = ema_batch(c1_s, 50)
        e200 = ema_batch(c1_s, 200)
        e50_a = e50.to_numpy(dtype=np.float64)
        e200_a = e200.to_numpy(dtype=np.float64)
        _, _, mh_h1 = macd_batch(c1_s, 12, 26, 9)
        mh_a = mh_h1.to_numpy(dtype=np.float64)
        rsi14 = wilder_rsi_batch(c1_s, 14)
        adx14, _, _ = adx_batch(h1_s, l1_s, c1_s, 14)
        dh20, dl20 = causal_donchian_prev(h1_s, l1_s, 20)
        ph3, pl3 = causal_confirmed_pivots(h1_s, l1_s, left=3, right=3)
        ph_ff = ph3.ffill().to_numpy(dtype=np.float64)
        pl_ff = pl3.ffill().to_numpy(dtype=np.float64)

        signals: List[TradeSignal] = []
        blocked: Dict[str, str] = {}
        raw_dirs: Dict[str, str] = {}
        be_buf = float(self.settings.BE_BUFFER_USD)
        sym = self.settings.SYMBOL

        def _track_gate_block(sid: str, raw_side_val: int, gated_side_val: int) -> None:
            if raw_side_val != 0:
                raw_dirs[sid] = "BUY" if raw_side_val == 1 else "SELL"
                if gated_side_val == 0 and sid not in blocked:
                    blocked[sid] = "D1_H4_TREND_MISALIGNED"

        def _emit_h1(
            sid: str,
            sname: str,
            side_int: int,
            sl_mult: float,
            tp_atr_mult: float,
            rscale: float = 1.0,
            be_excursion_r: Optional[float] = None,
            trail_mode: Optional[str] = None,
            trail_atr_mult: Optional[float] = None,
            ml_prob: Optional[float] = None,
            skip_micro_guard: bool = False,
            extra_meta: Optional[Dict[str, Any]] = None,
        ) -> None:
            if side_int == 0:
                return
            raw_dirs[sid] = "BUY" if side_int == 1 else "SELL"
            if (not skip_micro_guard) and (not guard_h1[-1]):
                blocked[sid] = (
                    f"H1_MICRO_GUARD (sp={sp1[-1]:.2f}, sp/atr={last_h1_sp_atr:.3f}, chop={last_h1_chop:.1f})"
                )
                return
            atr_v = float(atr_h1_a[-1])
            if not np.isfinite(atr_v) or atr_v <= 0.0:
                blocked[sid] = "H1_ATR_UNAVAILABLE"
                return
            is_buy = side_int == 1
            direction = "BUY" if is_buy else "SELL"
            c_val = float(c1_a[-1])
            stop_dist = round(atr_v * sl_mult, 2)
            tp_dist = round(atr_v * tp_atr_mult, 2)
            sl_px = round(c_val - stop_dist if is_buy else c_val + stop_dist, 2)
            tp_px = round(c_val + tp_dist if is_buy else c_val - tp_dist, 2)
            be_px = round(c_val + be_buf if is_buy else c_val - be_buf, 2)
            signals.append(
                TradeSignal(
                    strat_id=sid,
                    strat_name=sname,
                    tf="H1",
                    symbol=sym,
                    direction=direction,
                    entry_price=round(c_val, 2),
                    initial_sl=sl_px,
                    tp_price=tp_px,
                    break_even_price=be_px,
                    stop_dist_usd=stop_dist,
                    sl_atr_mult=sl_mult,
                    tp_r_mult=tp_atr_mult / sl_mult,
                    is_priority_9=True,
                    signal_time=latest_h1_open,
                    be_excursion_r=be_excursion_r,
                    priority_rank=get_priority_rank(sid, self.settings.LIVE_PROFILE),
                    rscale=rscale,
                    trail_mode=trail_mode,
                    trail_atr_mult=trail_atr_mult,
                    ml_prob=ml_prob,
                    metadata=extra_meta or {"source": "HYDROGEN_C5"},
                )
            )

        # 1. AETH_NR7_D1H4
        hl = h1_s - l1_s
        nr7_c5 = (hl < hl.rolling(6).min().shift(1)).fillna(False).to_numpy()
        raw_nr7 = np.where(
            nr7_c5 & (c1_a > e200_a) & (mh_a > 0) & (chop_h1 < 61.8),
            1,
            np.where(nr7_c5 & (c1_a < e200_a) & (mh_a < 0) & (chop_h1 < 61.8), -1, 0),
        )
        sig_nr7_arr = gate(raw_nr7)
        _track_gate_block("AETH_NR7_D1H4", int(raw_nr7[-1]), int(sig_nr7_arr[-1]))
        _emit_h1("AETH_NR7_D1H4", "AETH_NR7_D1H4", int(sig_nr7_arr[-1]), 1.5, 3.0)

        # 2. H_C_HGB (Frozen ML model gated setup + rscale 1.0/0.7, NO D1/H4 gate)
        dh_a = dh20.to_numpy(dtype=np.float64)
        dl_a = dl20.to_numpy(dtype=np.float64)
        rsi_a = rsi14.to_numpy(dtype=np.float64)
        rsi_prev = rsi14.shift(1).to_numpy(dtype=np.float64)
        raw_hc = np.where(
            (c1_a > dh_a) | ((c1_a > e50_a) & (rsi_prev < 42.0) & (rsi_a >= 42.0)),
            1,
            np.where((c1_a < dl_a) | ((c1_a < e50_a) & (rsi_prev > 58.0) & (rsi_a <= 58.0)), -1, 0),
        )
        sides_hc = edge_trigger(raw_hc)
        hc_side_last = int(sides_hc[-1]) if n1 > 0 else 0
        if hc_side_last != 0:
            raw_dirs["H_C_HGB"] = "BUY" if hc_side_last == 1 else "SELL"
        hc_diag: Dict[str, Any] = {"setup_side": hc_side_last, "prob": None, "rscale": None}
        if hc_side_last != 0:
            atr5 = wilder_atr_batch(h1_s, l1_s, c1_s, 5).to_numpy(dtype=np.float64)
            atr50 = wilder_atr_batch(h1_s, l1_s, c1_s, 50).to_numpy(dtype=np.float64)
            er_hc = (c1_s.diff(20).abs() / c1_s.diff(1).abs().rolling(20).sum().replace(0.0, np.nan)).to_numpy(dtype=np.float64)
            skew20 = c1_s.pct_change().rolling(20).skew().to_numpy(dtype=np.float64)
            adx_a = adx14.to_numpy(dtype=np.float64)
            atr_last = float(atr_h1_a[-1]) if np.isfinite(atr_h1_a[-1]) and atr_h1_a[-1] > 0 else np.nan
            atr50_last = float(atr50[-1]) if np.isfinite(atr50[-1]) and atr50[-1] > 0 else np.nan
            s_flt = float(hc_side_last)
            feat_vec = np.array([
                s_flt * ((c1_a[-1] - e50_a[-1]) / atr_last),
                s_flt * ((e50_a[-1] - e200_a[-1]) / atr_last),
                adx_a[-1] / 100.0,
                er_hc[-1],
                atr5[-1] / atr50_last,
                skew20[-1],
                s_flt * ((rsi_a[-1] - 50.0) / 50.0),
                sp1[-1] / atr_last,
            ], dtype=float)
            if np.all(np.isfinite(feat_vec)):
                clf = _load_hc_hgb_model(Path(self.settings.MODEL_PATH))
                if clf is not None:
                    prob = float(clf.predict_proba(feat_vec.reshape(1, -1))[0, 1])
                    rscale = 1.0 if prob >= 0.49 else 0.7
                    hc_diag = {"setup_side": hc_side_last, "prob": round(prob, 4), "rscale": rscale}
                    if prob >= 0.43:
                        _emit_h1(
                            "H_C_HGB",
                            "H_C_HGB_Meta_ML",
                            hc_side_last,
                            1.5,
                            2.5,
                            rscale=rscale,
                            ml_prob=round(prob, 4),
                            extra_meta={"source": "HYDROGEN_C5_ML", "ml_prob": round(prob, 4), "rscale": rscale},
                        )
                    else:
                        blocked["H_C_HGB"] = f"ML_PROB_BELOW_0.43 ({prob:.3f})"
                else:
                    blocked["H_C_HGB"] = "ML_MODEL_UNAVAILABLE"
            else:
                blocked["H_C_HGB"] = "ML_FEATURES_NOT_FINITE"

        # 3. S054 (KAMA + ER > 0.4 + D1/H4 gate)
        kama10, er10 = kama_batch(c1_s, 10, 2, 30)
        kama_a, er10_a = kama10.to_numpy(dtype=np.float64), er10.to_numpy(dtype=np.float64)
        raw54 = np.where((c1_a > kama_a) & (er10_a > 0.4), 1, np.where((c1_a < kama_a) & (er10_a > 0.4), -1, 0))
        sig54_edge = edge_trigger(raw54)
        sig54 = gate(sig54_edge)
        _track_gate_block("S054", int(sig54_edge[-1]), int(sig54[-1]))
        _emit_h1("S054", "KAMA_Adaptive_Trend", int(sig54[-1]), 2.0, 3.0)

        # 4. HYD3_H4_OTF (Closed H4 bar synchronized with H1 close timestamp)
        if h4 is not None and len(h4.get("C", [])) >= 6:
            h4_open_ts = pd.to_datetime(h4["times"], utc=True)
            h4_close_ts = pd.to_datetime(h4.get("close_times", h4["times"]), utc=True)
            h4_c_a = h4["C"].astype(np.float64)
            h4_h_s = pd.Series(h4["H"].astype(np.float64))
            h4_l_s = pd.Series(h4["L"].astype(np.float64))
            h4_c_s = pd.Series(h4_c_a)
            atr_h4 = wilder_atr_batch(h4_h_s, h4_l_s, h4_c_s, 14).to_numpy(dtype=np.float64)
            self.last_h4_atr14 = float(atr_h4[-1]) if np.isfinite(atr_h4[-1]) else 0.0

            has_explicit_ct = "close_times" in h1 and "close_times" in h4
            if has_explicit_ct:
                h4_just_closed = abs((h1_close_times.iloc[-1] - h4_close_ts.iloc[-1]).total_seconds()) <= 1.0
            else:
                h4_just_closed = (h1_times.iloc[-1].hour % 4 == 3) and (
                    abs((h1_times.iloc[-1] - h4_open_ts.iloc[-1]).total_seconds() - 3 * 3600) <= 60.0
                )

            if h4_just_closed:
                n4 = len(h4_c_a)
                sp4_arr = h4.get("SPREAD")
                if sp4_arr is not None and len(sp4_arr) == n4 and float(np.max(sp4_arr)) > 0.0:
                    sp4 = np.asarray(sp4_arr, dtype=np.float64).copy()
                    if current_spread > 0.0:
                        sp4[-1] = float(current_spread)
                else:
                    sp4 = np.full(n4, float(current_spread), dtype=np.float64)
                chop_h4 = causal_choppiness(h4_h_s, h4_l_s, h4_c_s, 14).to_numpy(dtype=np.float64)
                guard_h4, h4_chop_v, h4_sp_atr = self._eval_micro_guard_array(
                    sp4, atr_h4, chop_h4, max_spread=float(self.settings.MAX_SPREAD_USD)
                )

                otf_up = (h4_l_s > h4_l_s.shift(1)) & (h4_l_s.shift(1) > h4_l_s.shift(2)) & (h4_l_s.shift(2) > h4_l_s.shift(3))
                otf_dn = (h4_h_s < h4_h_s.shift(1)) & (h4_h_s.shift(1) < h4_h_s.shift(2)) & (h4_h_s.shift(2) < h4_h_s.shift(3))
                raw_otf = edge_trigger(np.where(otf_up.fillna(False), 1, np.where(otf_dn.fillna(False), -1, 0)))

                h4_htf_c, h4_htf_e50, h4_d1_e8, h4_d1_e21 = align_htf_d1_onto_ltf(
                    ltf_avail=pd.DatetimeIndex(h4_close_ts),
                    h4_close_ts=pd.DatetimeIndex(h4_close_ts),
                    h4_open=h4["O"].astype(np.float64),
                    h4_high=h4["H"].astype(np.float64),
                    h4_low=h4["L"].astype(np.float64),
                    h4_close=h4_c_a,
                    h4_open_ts=pd.DatetimeIndex(h4_open_ts),
                    d1_ind=d1,
                )
                sig_otf = self._apply_d1_h4_gate_arrays(raw_otf, h4_htf_c, h4_htf_e50, h4_d1_e8, h4_d1_e21)
                _track_gate_block("HYD3_H4_OTF", int(raw_otf[-1]), int(sig_otf[-1]))
                otf_side = int(sig_otf[-1])
                if otf_side != 0:
                    if not guard_h4[-1]:
                        blocked["HYD3_H4_OTF"] = f"H4_MICRO_GUARD (sp/atr={h4_sp_atr:.3f}, chop={h4_chop_v:.1f})"
                    elif np.isfinite(atr_h4[-1]) and atr_h4[-1] > 0.0:
                        is_buy = otf_side == 1
                        c4_val = float(h4_c_a[-1])
                        sd4 = round(float(atr_h4[-1]) * 1.5, 2)
                        tp4 = round(float(atr_h4[-1]) * 2.5, 2)
                        signals.append(
                            TradeSignal(
                                strat_id="HYD3_H4_OTF",
                                strat_name="H4_One_Time_Framing",
                                tf="H4",
                                symbol=sym,
                                direction="BUY" if is_buy else "SELL",
                                entry_price=round(c4_val, 2),
                                initial_sl=round(c4_val - sd4 if is_buy else c4_val + sd4, 2),
                                tp_price=round(c4_val + tp4 if is_buy else c4_val - tp4, 2),
                                break_even_price=round(c4_val + be_buf if is_buy else c4_val - be_buf, 2),
                                stop_dist_usd=sd4,
                                sl_atr_mult=1.5,
                                tp_r_mult=2.5 / 1.5,
                                is_priority_9=True,
                                signal_time=h4_open_ts.iloc[-1].to_pydatetime(),
                                be_excursion_r=None,
                                priority_rank=get_priority_rank("HYD3_H4_OTF", self.settings.LIVE_PROFILE),
                                rscale=1.0,
                                metadata={"source": "HYDROGEN_C5_H4"},
                            )
                        )

        # 5. HYD5_CHAND_D1H4 (D1/H4 gate BEFORE edge_trigger + H1 2.8x ATR Chandelier)
        _, _, _, bbw = bollinger_bands(c1_s, 20, 2.0)
        sqz = (bbw < bbw.rolling(120).quantile(0.30)).shift(1).fillna(False).to_numpy()
        raw_ch = np.where(sqz & (c1_a > ph_ff), 1, np.where(sqz & (c1_a < pl_ff), -1, 0))
        sig_ch = edge_trigger(gate(raw_ch))
        if int(raw_ch[-1]) != 0 and int(sig_ch[-1]) == 0 and int(gate(raw_ch)[-1]) == 0:
            _track_gate_block("HYD5_CHAND_D1H4", int(raw_ch[-1]), 0)
        _emit_h1(
            "HYD5_CHAND_D1H4",
            "Chandelier_Squeeze_Trail",
            int(sig_ch[-1]),
            2.0,
            6.0,
            trail_mode="H1_CHANDELIER",
            trail_atr_mult=float(self.settings.CHANDELIER_ATR_MULT),
            extra_meta={"source": "HYDROGEN_C5_CHANDELIER"},
        )

        # 6. HYD5_S058_D1H4 (Gann HiLo 10)
        hi_ma = sma_batch(h1_s, 10).shift(1).to_numpy(dtype=np.float64)
        lo_ma = sma_batch(l1_s, 10).shift(1).to_numpy(dtype=np.float64)
        raw58 = np.where(c1_a > hi_ma, 1, np.where(c1_a < lo_ma, -1, 0))
        sig58_edge = edge_trigger(raw58)
        sig58 = gate(sig58_edge)
        _track_gate_block("HYD5_S058_D1H4", int(sig58_edge[-1]), int(sig58[-1]))
        _emit_h1("HYD5_S058_D1H4", "Gann_HiLo_10_D1H4", int(sig58[-1]), 2.0, 3.0)

        # 7. HYD5_BRT_LONG_LDN (07..20 UTC bar open hour, long-only, D1/H4 gate BEFORE edge_trigger)
        hours_a = h1["HOURS"]
        adx_a = adx14.to_numpy(dtype=np.float64)
        win_brt = (hours_a >= 7) & (hours_a <= 20) & (adx_a >= 18.0)
        atr_safe = np.where(atr_h1_a > 0.0, atr_h1_a, np.nan)
        raw_brt = np.where(
            win_brt & (c1_a > ph_ff) & (np.abs(c1_a - o1_a) >= 0.5 * atr_h1_a) & (c1_a > e200_a) & (((c1_a - e50_a) / atr_safe) <= 4.0),
            1,
            0,
        )
        sig_brt = edge_trigger(gate(raw_brt))
        if int(raw_brt[-1]) != 0 and int(sig_brt[-1]) == 0 and int(gate(raw_brt)[-1]) == 0:
            _track_gate_block("HYD5_BRT_LONG_LDN", int(raw_brt[-1]), 0)
        _emit_h1("HYD5_BRT_LONG_LDN", "London_NY_Long_Breakout", int(sig_brt[-1]), 1.5, 3.0)

        # 8. HYD5_S006_D1H4_TP3 (Dual Thrust lookback=4, k=0.7 matching S006-V01 + D1/H4 gate)
        dates = pd.DatetimeIndex(h1_times).normalize()
        df_dt = pd.DataFrame({"d": dates, "o": o1_a, "h": h1_a, "l": l1_a, "c": c1_a})
        daily = df_dt.groupby("d", sort=True).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"))
        hh = daily["h"].rolling(4, min_periods=4).max().shift(1)
        lc = daily["c"].rolling(4, min_periods=4).min().shift(1)
        hc = daily["c"].rolling(4, min_periods=4).max().shift(1)
        ll = daily["l"].rolling(4, min_periods=4).min().shift(1)
        rng_dt = np.maximum(hh - lc, hc - ll)
        bands = pd.DataFrame({"up": daily["o"] + 0.7 * rng_dt, "dn": daily["o"] - 0.7 * rng_dt}, index=daily.index)
        merged_dt = pd.DataFrame({"d": dates}).merge(bands, left_on="d", right_index=True, how="left")
        up_a = merged_dt["up"].to_numpy(dtype=np.float64)
        dn_a = merged_dt["dn"].to_numpy(dtype=np.float64)
        raw06 = np.where(c1_a > up_a, 1, np.where(c1_a < dn_a, -1, 0))
        sig06_edge = edge_trigger(raw06)
        sig06 = gate(sig06_edge)
        _track_gate_block("HYD5_S006_D1H4_TP3", int(sig06_edge[-1]), int(sig06[-1]))
        _emit_h1("HYD5_S006_D1H4_TP3", "S006_Dual_Thrust_D1H4", int(sig06[-1]), 2.0, 3.0)

        # 9. S160 (19:00 UTC Close vs EMA50 + D1/H4 + H4 CHOP<=55 + H1 Hygiene + 1.5R BE)
        if n1 > 0 and int(hours_a[-1]) == 19 and np.isfinite(e50_a[-1]):
            raw160 = np.where((hours_a == 19) & (c1_a > e50_a), 1, np.where((hours_a == 19) & (c1_a < e50_a), -1, 0))
            sig160_gated = gate(raw160)
            _track_gate_block("S160", int(raw160[-1]), int(sig160_gated[-1]))
            sig160_dir = int(sig160_gated[-1])
            if sig160_dir != 0:
                rng160 = max(1e-9, float(h1_a[-1] - l1_a[-1]))
                cpos160 = ((float(c1_a[-1]) - float(l1_a[-1])) / rng160) if sig160_dir == 1 else ((float(h1_a[-1]) - float(c1_a[-1])) / rng160)
                atr_opt4_arr = h1.get("ATR14")
                atr_opt4_v = (
                    float(atr_opt4_arr[-1])
                    if (atr_opt4_arr is not None and len(atr_opt4_arr) > 0 and np.isfinite(atr_opt4_arr[-1]))
                    else float(atr_h1_a[-1])
                )
                if atr_opt4_arr is not None and len(atr_opt4_arr) >= 10:
                    med_atr50 = float(np.median(atr_opt4_arr[-50:]))
                else:
                    med_atr50 = atr_opt4_v
                h1_chop_v = (
                    float(h1["CHOP14"][-1])
                    if ("CHOP14" in h1 and len(h1["CHOP14"]) > 0 and np.isfinite(h1["CHOP14"][-1]))
                    else float(chop_h1[-1])
                )
                h4_chop_ok = False
                if h4 is not None and len(h4.get("C", [])) >= 15:
                    if "CHOP14" in h4 and len(h4["CHOP14"]) > 0:
                        h4_chop_160 = float(h4["CHOP14"][-1])
                    else:
                        h4_chop_160 = float(
                            causal_choppiness(
                                pd.Series(h4["H"].astype(np.float64)),
                                pd.Series(h4["L"].astype(np.float64)),
                                pd.Series(h4["C"].astype(np.float64)),
                                14,
                            ).iloc[-1]
                        )
                    h4_chop_ok = np.isfinite(h4_chop_160) and h4_chop_160 <= 55.0

                atr_w_v = float(atr_h1_a[-1]) if np.isfinite(atr_h1_a[-1]) else 0.0
                if not h4_chop_ok:
                    blocked["S160"] = "H4_CHOP_GT_55_OR_UNAVAIL"
                elif cpos160 < 0.55:
                    blocked["S160"] = f"WEAK_CLOSE_POS ({cpos160:.2f}<0.55)"
                elif not np.isfinite(h1_chop_v) or h1_chop_v > 55.0:
                    blocked["S160"] = f"H1_CHOP_GT_55 ({h1_chop_v:.1f})"
                elif not np.isfinite(atr_opt4_v) or atr_opt4_v <= 0.0 or (atr_opt4_v / max(0.1, med_atr50)) > 1.50:
                    blocked["S160"] = f"ATR_EXP_GT_1.5X ({atr_opt4_v / max(0.1, med_atr50):.2f}x)"
                elif (rng160 / max(0.01, atr_opt4_v)) > 2.0:
                    blocked["S160"] = f"CANDLE_SPIKE_GT_2ATR ({rng160 / max(0.01, atr_opt4_v):.2f}x)"
                elif sp1[-1] > float(self.settings.MAX_SPREAD_USD) or atr_w_v <= 0.0 or (sp1[-1] / max(0.01, atr_w_v)) > 0.06:
                    blocked["S160"] = f"MICRO_SPREAD_GUARD (sp={sp1[-1]:.2f})"
                else:
                    _emit_h1(
                        "S160",
                        "S160_Session_Closing_Drift",
                        sig160_dir,
                        1.2,
                        1.8,
                        be_excursion_r=float(self.settings.BE_EXCURSION_R),
                        skip_micro_guard=True,
                        extra_meta={"source": "HYDROGEN_C5"},
                    )

        # 10. S076-V01 (Connors RSI(2) <30/>70 Pullback + D1/H4 Align + Chop<=62 + ATR<=1.4x Crash-Knife Guard + 07..20 UTC + 1.25R BE)
        if n1 >= 20:
            rsi2_a = wilder_rsi_batch(c1_s, 2).to_numpy(dtype=np.float64)
            raw76 = np.where(rsi2_a < 30.0, 1, np.where(rsi2_a > 70.0, -1, 0))
            sig76_edge = edge_trigger(raw76)
            sig76_gated = gate(sig76_edge)
            _track_gate_block("S076-V01", int(sig76_edge[-1]), int(sig76_gated[-1]))
            sig76_dir = int(sig76_gated[-1])
            if sig76_dir != 0:
                hr_now = int(hours_a[-1])
                rng76 = max(1e-9, float(h1_a[-1] - l1_a[-1]))
                cpos76 = (
                    ((float(c1_a[-1]) - float(l1_a[-1])) / rng76)
                    if sig76_dir == 1
                    else ((float(h1_a[-1]) - float(c1_a[-1])) / rng76)
                )
                atr_o4_arr = h1.get("ATR14")
                atr_o4_v = (
                    float(atr_o4_arr[-1])
                    if (atr_o4_arr is not None and len(atr_o4_arr) > 0 and np.isfinite(atr_o4_arr[-1]))
                    else float(atr_h1_a[-1])
                )
                med50_v = float(np.median(atr_o4_arr[-50:])) if (atr_o4_arr is not None and len(atr_o4_arr) >= 10) else atr_o4_v
                chop76 = (
                    float(h1["CHOP14"][-1])
                    if ("CHOP14" in h1 and len(h1["CHOP14"]) > 0 and np.isfinite(h1["CHOP14"][-1]))
                    else float(chop_h1[-1])
                )
                atr_w_v = float(atr_h1_a[-1]) if np.isfinite(atr_h1_a[-1]) else 0.0
                if not (7 <= hr_now <= 20):
                    blocked["S076-V01"] = f"OUTSIDE_LIQUID_HOURS ({hr_now:02d} UTC)"
                elif cpos76 < 0.45:
                    blocked["S076-V01"] = f"WEAK_CLOSE_POS ({cpos76:.2f}<0.45)"
                elif not np.isfinite(chop76) or chop76 > 62.0:
                    blocked["S076-V01"] = f"H1_CHOP_GT_62 ({chop76:.1f})"
                elif not np.isfinite(atr_o4_v) or atr_o4_v <= 0.0 or (atr_o4_v / max(0.1, med50_v)) > 1.40:
                    blocked["S076-V01"] = f"ATR_EXP_GT_1.4X ({atr_o4_v / max(0.1, med50_v):.2f}x)"
                elif (rng76 / max(0.01, atr_o4_v)) > 1.9:
                    blocked["S076-V01"] = f"CANDLE_SPIKE_GT_1.9ATR ({rng76 / max(0.01, atr_o4_v):.2f}x)"
                elif sp1[-1] > float(self.settings.MAX_SPREAD_USD) or atr_w_v <= 0.0 or (sp1[-1] / max(0.01, atr_w_v)) > 0.06:
                    blocked["S076-V01"] = f"MICRO_SPREAD_GUARD (sp={sp1[-1]:.2f})"
                else:
                    _emit_h1(
                        "S076-V01",
                        "S076_V01_Connors_RSI2_Pullback",
                        sig76_dir,
                        1.5,
                        2.0,
                        be_excursion_r=1.25,
                        skip_micro_guard=True,
                        extra_meta={"source": "HYDROGEN_C5"},
                    )

        return signals, {
            "h1_micro_guard": bool(guard_h1[-1]) if len(guard_h1) > 0 else False,
            "h1_chop14": round(last_h1_chop, 2),
            "h1_spread_atr": round(last_h1_sp_ratio := last_h1_sp_atr, 4),
            "h1_wilder_atr14": round(self.last_h1_atr14_wilder, 2),
            "hc_hgb": hc_diag,
            "blocked": blocked,
            "raw_dirs": raw_dirs,
            "d1_bull": bool(d1_e8[-1] > d1_e21[-1]) if np.isfinite(d1_e8[-1]) and np.isfinite(d1_e21[-1]) else False,
            "h4_bull": bool(htf_c[-1] > htf_e50[-1]) if np.isfinite(htf_c[-1]) and np.isfinite(htf_e50[-1]) else False,
        }

    # --------------------------------------------------------------------------
    # Public Portfolio Evaluation & Diagnostics
    # --------------------------------------------------------------------------

    def evaluate_live_candle_signals(
        self,
        mtf_features: Dict[str, dict],
        current_spread: float = 0.25,
        now_utc: Optional[datetime] = None,
        active_tfs: Optional[set[str]] = None,
    ) -> List[TradeSignal]:
        """Evaluates all 14 locked AQ-Live strategies and returns priority-sorted signals."""
        h1 = mtf_features.get("H1")
        if h1 is None or len(h1.get("C", [])) < 30:
            return []
        if active_tfs is not None and "H1" not in active_tfs and "H4" not in active_tfs:
            return []

        if now_utc is None:
            close_ts = h1.get("close_times", h1["times"])
            last_ct = pd.Timestamp(close_ts.iloc[-1] if hasattr(close_ts, "iloc") else close_ts[-1])
            eval_dt = last_ct.tz_localize("UTC").to_pydatetime() if last_ct.tzinfo is None else last_ct.tz_convert("UTC").to_pydatetime()
        elif now_utc.tzinfo is None:
            eval_dt = now_utc.replace(tzinfo=timezone.utc)
        else:
            eval_dt = now_utc.astimezone(timezone.utc)

        macro = self._extract_macro_context(mtf_features)
        # Ensure Opt4 macro D1 also accepts H4-derived D1 when D1 feed omitted
        if not macro["d1_valid"] and mtf_features.get("H4") is not None:
            h4 = mtf_features["H4"]
            _, _, d1_e8, d1_e21 = align_htf_d1_onto_ltf(
                ltf_avail=pd.DatetimeIndex(pd.to_datetime(h1.get("close_times", h1["times"]), utc=True)),
                h4_close_ts=pd.DatetimeIndex(pd.to_datetime(h4.get("close_times", h4["times"]), utc=True)),
                h4_open=h4["O"].astype(np.float64),
                h4_high=h4["H"].astype(np.float64),
                h4_low=h4["L"].astype(np.float64),
                h4_close=h4["C"].astype(np.float64),
                h4_open_ts=pd.DatetimeIndex(pd.to_datetime(h4["times"], utc=True)),
                d1_ind=mtf_features.get("D1"),
            )
            if len(d1_e8) > 0 and np.isfinite(d1_e8[-1]) and np.isfinite(d1_e21[-1]):
                macro["d1_valid"] = True
                macro["d1_ema8"] = float(d1_e8[-1])
                macro["d1_ema21"] = float(d1_e21[-1])
                macro["d1_bull"] = float(d1_e8[-1]) > float(d1_e21[-1])
                macro["d1_bear"] = float(d1_e8[-1]) < float(d1_e21[-1])

        candidates: List[TradeSignal] = []

        # Group A: 4 Opt4 Funded-Shield strategies
        opt4_specs = [
            ("T2_08_F2_MACD_H1_H4", "F2_MACD_Hist_Acceleration", 1.5, 2.0),
            ("T3_11_F2_MACD_H1_Solo", "F2_MACD_Hist_Acceleration", 1.5, 2.0),
            ("T4_01_NR7_Squeeze_Classic", "NR7_Squeeze_Classic", 1.5, 2.0),
            ("M9_B5_Bollinger_Squeeze_H1", "M9_B5_Bollinger_Squeeze", 2.0, 2.5),
        ]
        tp_scale = float(self.settings.TP_R_MULTIPLIER)
        be_r = float(self.settings.BE_EXCURSION_R)
        be_buf = float(self.settings.BE_BUFFER_USD)
        c_val = float(h1["C"][-1])
        atr_opt4 = float(h1["ATR14"][-1])
        t_val = pd.Timestamp(h1["times"].iloc[-1] if hasattr(h1["times"], "iloc") else h1["times"][-1]).to_pydatetime()

        for s_id, s_name, sl_mult, base_tp_r in opt4_specs:
            l_arr, s_arr = self._eval_opt4_raw_signals(s_name, h1)
            for is_long, triggered in ((True, bool(l_arr[-1])), (False, bool(s_arr[-1]))):
                if not triggered:
                    continue
                passed, reason = self._passes_opt4_filters(s_id, is_long, h1, macro, eval_dt)
                if not passed:
                    logger.debug(f"[{s_id} Opt4 Shield] Rejected: {reason}")
                    continue
                direction = "BUY" if is_long else "SELL"
                stop_dist = round(atr_opt4 * sl_mult, 2)
                eff_tp_r = base_tp_r * tp_scale
                tp_dist = round(stop_dist * eff_tp_r, 2)
                candidates.append(
                    TradeSignal(
                        strat_id=s_id,
                        strat_name=s_name,
                        tf="H1",
                        symbol=self.settings.SYMBOL,
                        direction=direction,
                        entry_price=round(c_val, 2),
                        initial_sl=round(c_val - stop_dist if is_long else c_val + stop_dist, 2),
                        tp_price=round(c_val + tp_dist if is_long else c_val - tp_dist, 2),
                        break_even_price=round(c_val + be_buf if is_long else c_val - be_buf, 2),
                        stop_dist_usd=stop_dist,
                        sl_atr_mult=sl_mult,
                        tp_r_mult=eff_tp_r,
                        is_priority_9=True,
                        signal_time=t_val,
                        be_excursion_r=be_r,
                        priority_rank=get_priority_rank(s_id, self.settings.LIVE_PROFILE),
                        rscale=1.0,
                        metadata={"source": "AQ42_OPT4_SHIELD"},
                    )
                )

        # Group B: 10 Hydrogen C5 strategies
        hyd_signals, _ = self._build_hydrogen_signals(mtf_features, current_spread=current_spread)
        for sig in hyd_signals:
            if active_tfs is None or sig.tf in active_tfs:
                candidates.append(sig)
        if active_tfs is not None and "H1" not in active_tfs:
            candidates = [s for s in candidates if s.tf in active_tfs]

        # Enforce global AQ-Live C3_DH02_S5 causal hygiene filter (02:00 UTC open + >=5 same-color chase guard)
        filtered: List[TradeSignal] = []
        for sig in candidates:
            blk_reason = self._live_hygiene_block_reason(sig.direction, h1, eval_dt)
            if blk_reason:
                logger.debug(f"[{sig.strat_id} Live Hygiene] Rejected: {blk_reason}")
                continue
            filtered.append(sig)
        candidates = filtered

        # Sort deterministically by profile priority rank descending, then strat_id
        candidates.sort(key=lambda s: (-int(s.priority_rank), s.strat_id))
        return candidates

    def get_market_diagnostics(
        self,
        mtf_features: Dict[str, dict],
        current_spread: float = 0.25,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Returns comprehensive H1/H4/D1 regime & Micro Guard telemetry for cockpit."""
        h1 = mtf_features.get("H1")
        if h1 is None or len(h1.get("C", [])) < 30:
            return {"status": "WARMING_UP", "bars_available": 0 if h1 is None else len(h1.get("C", []))}

        now_utc = now_utc or datetime.now(timezone.utc)
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=timezone.utc)

        macro = self._extract_macro_context(mtf_features)
        if not macro["d1_valid"] and mtf_features.get("H4") is not None:
            h4 = mtf_features["H4"]
            _, _, d1_e8, d1_e21 = align_htf_d1_onto_ltf(
                ltf_avail=pd.DatetimeIndex(pd.to_datetime(h1.get("close_times", h1["times"]), utc=True)),
                h4_close_ts=pd.DatetimeIndex(pd.to_datetime(h4.get("close_times", h4["times"]), utc=True)),
                h4_open=h4["O"].astype(np.float64),
                h4_high=h4["H"].astype(np.float64),
                h4_low=h4["L"].astype(np.float64),
                h4_close=h4["C"].astype(np.float64),
                h4_open_ts=pd.DatetimeIndex(pd.to_datetime(h4["times"], utc=True)),
                d1_ind=mtf_features.get("D1"),
            )
            if len(d1_e8) > 0 and np.isfinite(d1_e8[-1]) and np.isfinite(d1_e21[-1]):
                macro["d1_valid"] = True
                macro["d1_ema8"] = float(d1_e8[-1])
                macro["d1_ema21"] = float(d1_e21[-1])
                macro["d1_bull"] = float(d1_e8[-1]) > float(d1_e21[-1])
                macro["d1_bear"] = float(d1_e8[-1]) < float(d1_e21[-1])

        hyd_signals, hyd_diag = self._build_hydrogen_signals(mtf_features, current_spread=current_spread)
        emitted_c5 = {sig.strat_id: sig for sig in hyd_signals}
        wed_ny = bool(getattr(self.settings, "OPT4_WED_NY_BLACKOUT", True))
        blackout = get_opt4_blackout_reason(now_utc, wed_ny_blackout=wed_ny)

        strat_states: List[Dict[str, Any]] = []
        for s in self.catalog:
            sid = s["id"]
            if sid in self.opt4_ids:
                l_arr, s_arr = self._eval_opt4_raw_signals(s["name"], h1)
                raw_dir = "BUY" if bool(l_arr[-1]) else ("SELL" if bool(s_arr[-1]) else "NONE")
                if raw_dir == "NONE":
                    st_status = "NO_PATTERN"
                else:
                    ok, reason = self._passes_opt4_filters(sid, raw_dir == "BUY", h1, macro, now_utc)
                    st_status = "READY" if ok else reason
            else:
                if sid in emitted_c5:
                    raw_dir = emitted_c5[sid].direction
                    st_status = "READY"
                elif sid in hyd_diag["blocked"]:
                    raw_dir = hyd_diag.get("raw_dirs", {}).get(sid, "NONE")
                    st_status = hyd_diag["blocked"][sid]
                else:
                    raw_dir = "NONE"
                    st_status = "NO_PATTERN"

            if st_status == "READY" and raw_dir in ("BUY", "SELL"):
                hyg_blk = self._live_hygiene_block_reason(raw_dir, h1, now_utc)
                if hyg_blk:
                    st_status = hyg_blk

            strat_states.append(
                {
                    "id": sid,
                    "source": s.get("source", "HYDROGEN_C5"),
                    "raw_signal": raw_dir,
                    "status": st_status,
                    "priority_rank": int(s.get("priority_rank", 1)),
                }
            )

        c_arr = h1["C"]
        e200 = h1["EMA200"]
        atr_arr = h1["ATR14"]
        win_atr = atr_arr[-50:] if len(atr_arr) >= 10 else atr_arr
        med_atr = float(np.median(win_atr)) if len(win_atr) > 0 else float(atr_arr[-1])
        atr_ratio = float(atr_arr[-1]) / max(med_atr, 0.1)

        d1_trend = (
            "BULLISH" if (hyd_diag.get("d1_bull") or macro["d1_bull"])
            else ("BEARISH" if macro["d1_bear"] else "UNKNOWN")
        )
        h4_trend = (
            "BULLISH" if (hyd_diag.get("h4_bull") or macro["h4_bull"])
            else ("BEARISH" if macro["h4_bear"] else "UNKNOWN")
        )

        d1_bias = "BULL" if d1_trend == "BULLISH" else ("BEAR" if d1_trend == "BEARISH" else "UNKNOWN")
        h4_bias = "BULL" if h4_trend == "BULLISH" else ("BEAR" if h4_trend == "BEARISH" else "UNKNOWN")

        return {
            "ready": True,
            "status": "READY",
            "eval_dt_utc": now_utc.isoformat(),
            "live_profile": self.settings.LIVE_PROFILE,
            "active_strategies": len(self.active_ids),
            "h1_close": round(float(c_arr[-1]), 2),
            "h1_ema200": round(float(e200[-1]), 2),
            "h1_trend": "BULLISH" if c_arr[-1] > e200[-1] else "BEARISH",
            "h1_atr14": round(float(atr_arr[-1]), 2),
            "h1_wilder_atr14": hyd_diag["h1_wilder_atr14"],
            "h1_atr_expansion": round(atr_ratio, 2),
            "h1_chop14": hyd_diag["h1_chop14"],
            "h1_spread_usd": round(float(current_spread), 2),
            "spread_usd": round(float(current_spread), 2),
            "h1_spread_atr_ratio": hyd_diag["h1_spread_atr"],
            "spread_atr_ratio": hyd_diag["h1_spread_atr"],
            "h1_micro_guard_passed": hyd_diag["h1_micro_guard"],
            "h1_macd_hist": round(float(h1["MACD_HIST"][-1]), 3),
            "h1_squeeze": bool(h1["SQUEEZE"][-1]),
            "h1_nr7": bool(h1["NR7"][-1]),
            "h4_trend": h4_trend,
            "h4_bias": h4_bias,
            "h4_chop14": round(macro["h4_chop"], 1) if macro["h4_chop"] is not None else None,
            "d1_trend": d1_trend,
            "d1_bias": d1_bias,
            "d1_ema8": round(macro["d1_ema8"], 2) if macro["d1_ema8"] is not None else None,
            "d1_ema21": round(macro["d1_ema21"], 2) if macro["d1_ema21"] is not None else None,
            "opt4_blackout_active": blackout is not None,
            "opt4_blackout": blackout or "OPEN",
            "opt4_blackout_reason": blackout or "CLEAR (ACTIVE)",
            "c5_exempt_from_opt4_blackouts": True,
            "hc_hgb": hyd_diag["hc_hgb"],
            "c5_blocked_reasons": hyd_diag["blocked"],
            "strategies": strat_states,
        }
