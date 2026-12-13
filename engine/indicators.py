"""
engine/indicators.py
--------------------
Strictly causal indicators for AQ-Live:
  1. Legacy causal Opt4 indicator suite (`build_candle_features`) matching AQ-funded Opt4 exactly.
  2. Hydrogen C5 causal batch indicator suite (`ema_batch`, `wilder_atr_batch`, `wilder_rsi_batch`,
     `macd_batch`, `adx_batch`, `kama_batch`, `bollinger_bands`, `causal_donchian_prev`,
     `causal_confirmed_pivots`, `causal_choppiness`, `edge_trigger`, `build_hydrogen_features`,
     `extract_hc_hgb_features_matrix`) matching Trading_Research_Lab bit-for-bit.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple
import numpy as np
import pandas as pd


# ==============================================================================
# 1. Opt4 Legacy Causal Indicators (preserved for exact Opt4 parity)
# ==============================================================================

def calc_ema(arr: np.ndarray, period: int) -> np.ndarray:
    alpha = 2.0 / (period + 1.0)
    out = np.empty_like(arr, dtype=np.float64)
    if len(arr) == 0:
        return out
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def calc_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    if n == 0:
        return np.array([], dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(
            high[i] - low[i],
            abs(high[i] - close[i - 1]),
            abs(low[i] - close[i - 1]),
        )
    atr = np.empty(n, dtype=np.float64)
    atr[0] = tr[0]
    alpha = 1.0 / period
    for i in range(1, n):
        atr[i] = (1.0 - alpha) * atr[i - 1] + alpha * tr[i]
    return atr


def calc_macd(close: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9):
    ef = calc_ema(close, fast)
    es = calc_ema(close, slow)
    line = ef - es
    sig = calc_ema(line, signal)
    return line, sig, line - sig


def calc_bollinger_and_keltner(close: np.ndarray, atr: np.ndarray, period: int = 20):
    s = pd.Series(close)
    sma = s.rolling(period, min_periods=1).mean().values
    std = s.rolling(period, min_periods=1).std(ddof=0).fillna(0).values
    bb_up = sma + 2.0 * std
    bb_lo = sma - 2.0 * std
    kc_mid = calc_ema(close, period)
    kc_up = kc_mid + 1.5 * atr
    kc_lo = kc_mid - 1.5 * atr
    squeeze = (bb_up < kc_up) & (bb_lo > kc_lo)
    return bb_up, bb_lo, sma, kc_up, kc_lo, kc_mid, squeeze


def calc_choppiness(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    if n == 0:
        return np.array([], dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(
            high[i] - low[i],
            abs(high[i] - close[i - 1]),
            abs(low[i] - close[i - 1]),
        )
    tr_s = pd.Series(tr)
    h_s = pd.Series(high)
    l_s = pd.Series(low)
    sum_tr = tr_s.rolling(period, min_periods=period).sum().values
    max_hi = h_s.rolling(period, min_periods=period).max().values
    min_lo = l_s.rolling(period, min_periods=period).min().values
    rng = max_hi - min_lo
    ratio = np.where(rng > 0, sum_tr / np.maximum(rng, 1e-6), 1.0)
    chop = np.where(np.isnan(ratio), 50.0, 100.0 * np.log10(np.maximum(ratio, 1.0)) / np.log10(float(period)))
    return np.clip(chop, 0.0, 100.0)


def calc_nr7(rng: np.ndarray) -> np.ndarray:
    n = len(rng)
    out = np.zeros(n, dtype=bool)
    for i in range(6, n):
        r = rng[i]
        if all(r < rng[j] for j in range(i - 6, i)):
            out[i] = True
    return out


def build_candle_features(df_bars: pd.DataFrame) -> dict:
    """
    Computes strictly causal AQ-Live OHLCV & Opt4 indicators from closed bar OHLC DataFrame.
    Also preserves raw spread column/array when available for Hydrogen Micro Guard.
    """
    o_col = "open_bid" if "open_bid" in df_bars.columns else "open"
    h_col = "high_bid" if "high_bid" in df_bars.columns else "high"
    l_col = "low_bid" if "low_bid" in df_bars.columns else "low"
    c_col = "close_bid" if "close_bid" in df_bars.columns else "close"

    O = df_bars[o_col].values.astype(np.float64)
    H = df_bars[h_col].values.astype(np.float64)
    L = df_bars[l_col].values.astype(np.float64)
    C = df_bars[c_col].values.astype(np.float64)

    if "spread_usd" in df_bars.columns:
        sp = df_bars["spread_usd"].values.astype(np.float64)
    elif "close_ask" in df_bars.columns:
        sp = df_bars["close_ask"].values.astype(np.float64) - C
    elif "spread" in df_bars.columns:
        raw_sp = df_bars["spread"].values.astype(np.float64)
        sp = np.where(raw_sp > 5.0, raw_sp * 0.01, raw_sp)
    else:
        sp = np.zeros(len(C), dtype=np.float64)

    if "time" in df_bars.columns:
        times = pd.to_datetime(df_bars["time"])
    else:
        times = pd.Series(df_bars.index, index=df_bars.index)
        times = pd.to_datetime(times)

    if times.dt.tz is None:
        times_utc = times.dt.tz_localize("UTC")
    else:
        times_utc = times.dt.tz_convert("UTC")
    hours = times_utc.dt.hour.to_numpy()

    if "close_time" in df_bars.columns:
        ct = pd.to_datetime(df_bars["close_time"])
        close_times_utc = ct.dt.tz_localize("UTC") if ct.dt.tz is None else ct.dt.tz_convert("UTC")
    elif "availability_ts" in df_bars.columns:
        ct = pd.to_datetime(df_bars["availability_ts"])
        close_times_utc = ct.dt.tz_localize("UTC") if ct.dt.tz is None else ct.dt.tz_convert("UTC")
    else:
        close_times_utc = times_utc

    atr14 = calc_atr(H, L, C, 14)
    atr_sma50 = pd.Series(atr14).rolling(50, min_periods=1).mean().values
    ema8 = calc_ema(C, 8)
    ema20 = calc_ema(C, 20)
    ema21 = calc_ema(C, 21)
    ema50 = calc_ema(C, 50)
    ema200 = calc_ema(C, 200)

    macd_l, macd_s, macd_h = calc_macd(C, 12, 26, 9)
    bb_u, bb_l, bb_m, kc_u, kc_l, kc_m, squeeze = calc_bollinger_and_keltner(C, atr14, 20)
    chop14 = calc_choppiness(H, L, C, 14)

    body = np.abs(C - O)
    rng = H - L
    nr7 = calc_nr7(rng)

    return {
        "O": O, "H": H, "L": L, "C": C, "SPREAD": sp,
        "times": times_utc, "close_times": close_times_utc, "HOURS": hours,
        "ATR14": atr14, "ATR_SMA50": atr_sma50,
        "EMA8": ema8, "EMA20": ema20, "EMA21": ema21, "EMA50": ema50, "EMA200": ema200,
        "MACD_LINE": macd_l, "MACD_SIG": macd_s, "MACD_HIST": macd_h,
        "BB_UPPER": bb_u, "BB_LOWER": bb_l, "BB_MID": bb_m,
        "KC_UPPER": kc_u, "KC_LOWER": kc_l, "KC_MID": kc_m, "SQUEEZE": squeeze,
        "CHOP14": chop14,
        "BODY": body, "RNG": rng, "NR7": nr7,
    }


# ==============================================================================
# 2. Hydrogen C5 Causal Batch Indicators (SMA-seeded EMA / Wilder ATR / ML)
# ==============================================================================

def sma_batch(values: pd.Series, period: int) -> pd.Series:
    return values.rolling(window=int(period), min_periods=int(period)).mean()


def ema_batch(values: pd.Series, period: int) -> pd.Series:
    """Standard EMA initialized with first `period` SMA, strictly causal."""
    arr = values.to_numpy(dtype=np.float64)
    n = len(arr)
    p = int(period)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < p or p <= 0:
        return pd.Series(out, index=values.index)
    alpha = 2.0 / (p + 1.0)
    prev = float(np.sum(arr[:p])) / p
    out[p - 1] = prev
    for i in range(p, n):
        prev = alpha * arr[i] + (1.0 - alpha) * prev
        out[i] = prev
    return pd.Series(out, index=values.index)


def wilder_atr_batch(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's ATR initialized on SMA of first `period` true ranges."""
    h = high.to_numpy(dtype=np.float64)
    l = low.to_numpy(dtype=np.float64)
    c = close.to_numpy(dtype=np.float64)
    n = len(c)
    p = int(period)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < p or p <= 0:
        return pd.Series(out, index=close.index)
    tr_sum = h[0] - l[0]
    for i in range(1, p):
        tr_sum += max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    atr = tr_sum / p
    out[p - 1] = atr
    for i in range(p, n):
        tr = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        atr = (atr * (p - 1) + tr) / p
        out[i] = atr
    return pd.Series(out, index=close.index)


def wilder_rsi_batch(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI strictly causal with SMA seed over first `period` changes."""
    c = close.to_numpy(dtype=np.float64)
    n = len(c)
    p = int(period)
    out = np.full(n, np.nan, dtype=np.float64)
    if n <= p or p <= 0:
        return pd.Series(out, index=close.index)
    g_sum = 0.0
    l_sum = 0.0
    for i in range(1, p + 1):
        d = c[i] - c[i - 1]
        if d > 0.0:
            g_sum += d
        elif d < 0.0:
            l_sum += -d
    avg_g = g_sum / p
    avg_l = l_sum / p
    out[p] = 100.0 if avg_l == 0.0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l)
    for i in range(p + 1, n):
        d = c[i] - c[i - 1]
        g = d if d > 0.0 else 0.0
        l = -d if d < 0.0 else 0.0
        avg_g = (avg_g * (p - 1) + g) / p
        avg_l = (avg_l * (p - 1) + l) / p
        out[i] = 100.0 if avg_l == 0.0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l)
    return pd.Series(out, index=close.index)


def macd_batch(close: pd.Series, fast: int = 12, slow: int = 26, sig: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
    ef = ema_batch(close, fast)
    es = ema_batch(close, slow)
    line = ef - es
    first_valid = line.first_valid_index()
    if first_valid is None:
        nan_s = pd.Series(np.nan, index=close.index)
        return line, nan_s, nan_s
    pos = line.index.get_loc(first_valid)
    sig_tail = ema_batch(line.iloc[pos:], sig)
    signal = pd.Series(np.nan, index=close.index, dtype=float)
    signal.iloc[pos:] = sig_tail.values
    return line, signal, line - signal


def adx_batch(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> Tuple[pd.Series, pd.Series, pd.Series]:
    h = high.to_numpy(dtype=np.float64)
    l = low.to_numpy(dtype=np.float64)
    c = close.to_numpy(dtype=np.float64)
    n = len(c)
    p = int(period)
    adx = np.full(n, np.nan, dtype=np.float64)
    pdi = np.full(n, np.nan, dtype=np.float64)
    ndi = np.full(n, np.nan, dtype=np.float64)
    if n < 2 * p + 1:
        return pd.Series(adx, index=close.index), pd.Series(pdi, index=close.index), pd.Series(ndi, index=close.index)

    tr = np.zeros(n, dtype=np.float64)
    pdm = np.zeros(n, dtype=np.float64)
    ndm = np.zeros(n, dtype=np.float64)
    for i in range(1, n):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        up = h[i] - h[i - 1]
        dn = l[i - 1] - l[i]
        pdm[i] = up if (up > dn and up > 0) else 0.0
        ndm[i] = dn if (dn > up and dn > 0) else 0.0

    atr_s = float(np.sum(tr[1 : p + 1]))
    pdm_s = float(np.sum(pdm[1 : p + 1]))
    ndm_s = float(np.sum(ndm[1 : p + 1]))
    dx_arr = np.full(n, np.nan, dtype=np.float64)

    for i in range(p, n):
        if i > p:
            atr_s = atr_s - atr_s / p + tr[i]
            pdm_s = pdm_s - pdm_s / p + pdm[i]
            ndm_s = ndm_s - ndm_s / p + ndm[i]
        pi = 100.0 * pdm_s / atr_s if atr_s > 0 else 0.0
        ni = 100.0 * ndm_s / atr_s if atr_s > 0 else 0.0
        pdi[i] = pi
        ndi[i] = ni
        dx_arr[i] = 100.0 * abs(pi - ni) / (pi + ni) if (pi + ni) > 0 else 0.0

    start_adx = 2 * p - 1
    if start_adx < n:
        adx_val = float(np.nanmean(dx_arr[p : start_adx + 1]))
        adx[start_adx] = adx_val
        for i in range(start_adx + 1, n):
            adx_val = (adx_val * (p - 1) + dx_arr[i]) / p
            adx[i] = adx_val
    return pd.Series(adx, index=close.index), pd.Series(pdi, index=close.index), pd.Series(ndi, index=close.index)


def kama_batch(close: pd.Series, er_period: int = 10, fast: int = 2, slow: int = 30) -> Tuple[pd.Series, pd.Series]:
    c = close.to_numpy(dtype=np.float64)
    n = len(c)
    kama = np.full(n, np.nan, dtype=np.float64)
    er_arr = np.full(n, np.nan, dtype=np.float64)
    if n <= er_period:
        return pd.Series(kama, index=close.index), pd.Series(er_arr, index=close.index)
    fast_sc = 2.0 / (fast + 1.0)
    slow_sc = 2.0 / (slow + 1.0)
    diffs = np.abs(np.diff(c, prepend=c[0]))
    kama[er_period - 1] = c[er_period - 1]
    for i in range(er_period, n):
        change = abs(c[i] - c[i - er_period])
        vol = np.sum(diffs[i - er_period + 1 : i + 1])
        er = (change / vol) if vol > 0 else 0.0
        er_arr[i] = er
        sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2
        prev = kama[i - 1] if not np.isnan(kama[i - 1]) else c[i - 1]
        kama[i] = prev + sc * (c[i] - prev)
    return pd.Series(kama, index=close.index), pd.Series(er_arr, index=close.index)


def bollinger_bands(close: pd.Series, period: int = 20, num_std: float = 2.0) -> Tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    mid = sma_batch(close, period)
    sd = close.rolling(period, min_periods=period).std(ddof=0)
    up = mid + num_std * sd
    dn = mid - num_std * sd
    bw = (up - dn) / mid.replace(0.0, np.nan)
    return mid, up, dn, bw


def causal_donchian_prev(high: pd.Series, low: pd.Series, period: int) -> Tuple[pd.Series, pd.Series]:
    prev_h = high.rolling(window=period, min_periods=period).max().shift(1)
    prev_l = low.rolling(window=period, min_periods=period).min().shift(1)
    return prev_h, prev_l


def causal_confirmed_pivots(high: pd.Series, low: pd.Series, left: int = 3, right: int = 3) -> Tuple[pd.Series, pd.Series]:
    h = high.to_numpy(dtype=float)
    l = low.to_numpy(dtype=float)
    n = len(h)
    ph = np.full(n, np.nan, dtype=float)
    pl = np.full(n, np.nan, dtype=float)
    for i in range(left + right, n):
        p = i - right
        win_h = h[p - left : p + right + 1]
        win_l = l[p - left : p + right + 1]
        if h[p] == np.max(win_h) and np.sum(win_h == h[p]) == 1:
            ph[i] = h[p]
        if l[p] == np.min(win_l) and np.sum(win_l == l[p]) == 1:
            pl[i] = l[p]
    return pd.Series(ph, index=high.index), pd.Series(pl, index=low.index)


def causal_choppiness(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    prev_c = close.shift(1)
    tr = np.maximum(high - low, np.maximum((high - prev_c).abs(), (low - prev_c).abs()))
    s_tr = tr.rolling(period).sum()
    s_hi = high.rolling(period).max()
    s_lo = low.rolling(period).min()
    rng = (s_hi - s_lo).replace(0.0, np.nan)
    chop = (100.0 / np.log10(float(period))) * np.log10((s_tr / rng).clip(lower=1e-9))
    return chop.clip(0.0, 100.0)


def edge_trigger(raw_state: np.ndarray) -> np.ndarray:
    """Emit +1/-1 only on state transition to prevent spamming every bar."""
    out = np.zeros(len(raw_state), dtype=np.int64)
    for i in range(1, len(raw_state)):
        if raw_state[i] != 0 and raw_state[i] != raw_state[i - 1]:
            out[i] = int(raw_state[i])
    return out


def align_htf_d1_onto_ltf(
    ltf_avail: pd.DatetimeIndex,
    h4_close_ts: pd.DatetimeIndex,
    h4_open: np.ndarray,
    h4_high: np.ndarray,
    h4_low: np.ndarray,
    h4_close: np.ndarray,
    h4_open_ts: Optional[pd.DatetimeIndex] = None,
    d1_ind: Optional[dict] = None,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Causally aligns completed H4 Close / H4 EMA50 and completed D1 EMA8 / D1 EMA21
    onto an LTF close-time index (`merge_asof(..., direction='backward', allow_exact_matches=True)`).
    Prefers resampling H4 bars into daily UTC bars when >= 25 daily bars exist (matching
    Trading_Research_Lab `causal_d1_from_h4` exactly), falling back cleanly to `d1_ind`
    when only short H4 history is available.
    """
    n_ltf = len(ltf_avail)
    n_h4 = len(h4_close)
    if n_ltf == 0:
        empty = np.array([], dtype=np.float64)
        return empty, empty, empty, empty

    ltf_df = pd.DataFrame({"_ltf_avail": pd.to_datetime(ltf_avail, utc=True)})

    # H4 features
    if n_h4 > 0:
        h4_c_s = pd.Series(h4_close)
        h4_e50 = ema_batch(h4_c_s, 50).to_numpy(dtype=np.float64)
        h4_df = pd.DataFrame({
            "_avail": pd.to_datetime(h4_close_ts, utc=True),
            "htf_close": h4_close.astype(np.float64),
            "htf_ema50": h4_e50,
        }).sort_values("_avail")
        m_h4 = pd.merge_asof(ltf_df, h4_df, left_on="_ltf_avail", right_on="_avail", direction="backward", allow_exact_matches=True)
        htf_close_arr = m_h4["htf_close"].to_numpy(dtype=np.float64)
        htf_ema50_arr = m_h4["htf_ema50"].to_numpy(dtype=np.float64)
    else:
        htf_close_arr = np.full(n_ltf, np.nan, dtype=np.float64)
        htf_ema50_arr = np.full(n_ltf, np.nan, dtype=np.float64)

    # D1 features (prefer H4-resampled daily matching causal_d1_from_h4 when >= 25 UTC days exist)
    d1_ema8_arr = np.full(n_ltf, np.nan, dtype=np.float64)
    d1_ema21_arr = np.full(n_ltf, np.nan, dtype=np.float64)

    used_h4_d1 = False
    if n_h4 > 0 and h4_open_ts is not None:
        raw_h4 = pd.DataFrame(
            {
                "o": h4_open,
                "h": h4_high,
                "l": h4_low,
                "c": h4_close,
                "availability_ts": pd.to_datetime(h4_close_ts, utc=True),
            },
            index=pd.to_datetime(h4_open_ts, utc=True),
        )
        d1_res = (
            raw_h4.resample("1D")
            .agg({"o": "first", "h": "max", "l": "min", "c": "last", "availability_ts": "max"})
            .dropna(subset=["c"])
        )
        if len(d1_res) >= 25:
            d1_res["d1_ema8"] = ema_batch(d1_res["c"], 8)
            d1_res["d1_ema21"] = ema_batch(d1_res["c"], 21)
            # A UTC daily candle only becomes closed & knowable at next day 00:00 UTC
            d1_avail_utc = pd.to_datetime(d1_res.index.normalize(), utc=True) + pd.Timedelta(days=1)
            d1_df = pd.DataFrame({
                "_avail": d1_avail_utc,
                "d1_ema8": d1_res["d1_ema8"].to_numpy(dtype=np.float64),
                "d1_ema21": d1_res["d1_ema21"].to_numpy(dtype=np.float64),
            }).sort_values("_avail")
            m_d1 = pd.merge_asof(ltf_df, d1_df, left_on="_ltf_avail", right_on="_avail", direction="backward", allow_exact_matches=True)
            d1_ema8_arr = m_d1["d1_ema8"].to_numpy(dtype=np.float64)
            d1_ema21_arr = m_d1["d1_ema21"].to_numpy(dtype=np.float64)
            used_h4_d1 = True

    if (not used_h4_d1) and d1_ind is not None and len(d1_ind.get("C", [])) >= 22:
        d1_c = pd.Series(d1_ind["C"].astype(np.float64))
        d1_ts = pd.to_datetime(d1_ind["close_times"] if "close_times" in d1_ind else d1_ind["times"], utc=True)
        d1_df = pd.DataFrame({
            "_avail": d1_ts,
            "d1_ema8": ema_batch(d1_c, 8).to_numpy(dtype=np.float64),
            "d1_ema21": ema_batch(d1_c, 21).to_numpy(dtype=np.float64),
        }).sort_values("_avail")
        m_d1 = pd.merge_asof(ltf_df, d1_df, left_on="_ltf_avail", right_on="_avail", direction="backward", allow_exact_matches=True)
        d1_ema8_arr = m_d1["d1_ema8"].to_numpy(dtype=np.float64)
        d1_ema21_arr = m_d1["d1_ema21"].to_numpy(dtype=np.float64)

    return htf_close_arr, htf_ema50_arr, d1_ema8_arr, d1_ema21_arr
