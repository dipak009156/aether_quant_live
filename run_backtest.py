"""
run_backtest.py
---------------
AQ-Live Closed-Bar Causal Verification & Simulation Runner.
Exercises the actual production AQ-Live modules end-to-end:
  - config.settings.Settings
  - engine.indicators (Opt4 + Hydrogen C5 causal suite)
  - engine.strategy.StrategyEngine (14 bots incl. frozen H_C_HGB, S160 & S076-V01)
  - engine.risk_manager.RiskManager (1.50% * rscale, hedging, same-dir & max-open caps)

Usage:
    python run_backtest.py
    python run_backtest.py --profile GROWTH_MAX5 --account-size 1000
    python run_backtest.py --profile SAFE_MAX3 --account-size 1000
"""
from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

AETHER_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(AETHER_ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config.settings import Settings
from engine.indicators import build_candle_features, wilder_atr_batch
from engine.risk_manager import RiskManager
from engine.strategy import StrategyEngine


def _build_synthetic_gold_h1(bars: int = 960, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    end_dt = pd.Timestamp("2026-06-01 00:00:00", tz="UTC")
    times = pd.date_range(end=end_dt, periods=bars, freq="1h")
    drift = np.where(np.arange(bars) < bars // 2, 0.45, -0.35)
    noise = rng.normal(0.0, 2.4, size=bars)
    close = 2600.0 + np.cumsum(drift + noise)
    open_p = np.roll(close, 1)
    open_p[0] = close[0] - 0.5
    spread_w = rng.uniform(1.0, 5.0, size=bars)
    high = np.maximum(open_p, close) + spread_w
    low = np.minimum(open_p, close) - rng.uniform(1.0, 5.0, size=bars)
    vol = rng.integers(150, 1200, size=bars)
    return pd.DataFrame({
        "time": times,
        "close_time": times + pd.Timedelta(hours=1),
        "open": open_p,
        "high": high,
        "low": low,
        "close": close,
        "tick_volume": vol,
        "spread_usd": np.full(bars, 0.25),
    })


def _resample_ohlcv(df_h1: pd.DataFrame, rule: str) -> pd.DataFrame:
    df = df_h1.copy().set_index("time")
    res = df.resample(rule).agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "tick_volume": "sum",
        "spread_usd": "last",
    }).dropna().reset_index()
    delta = pd.Timedelta(rule)
    res["close_time"] = res["time"] + delta
    return res


def run_aqlive_engine_smoke_replay(profile: str = "GROWTH_MAX5", account_size: float = 1000.0) -> Dict[str, float]:
    settings = Settings(
        MT5_ENABLED=False,
        TELEGRAM_ENABLED=False,
        LIVE_PROFILE=profile,
        LIVE_ACCOUNT_SIZE=account_size,
    )
    strategy = StrategyEngine(settings)
    risk = RiskManager(settings)

    df_h1 = _build_synthetic_gold_h1(bars=960)
    equity = account_size
    peak_eq = equity
    open_trades: List[dict] = []
    closed_trades = 0
    wins = 0
    candidate_hits = 0

    for i in range(300, len(df_h1)):
        bar = df_h1.iloc[i]
        t_close = bar["close_time"].to_pydatetime()
        slice_h1 = df_h1.iloc[: i + 1]
        atr_series = wilder_atr_batch(slice_h1["high"], slice_h1["low"], slice_h1["close"], 14)
        cur_atr = float(atr_series.iloc[-1]) if pd.notna(atr_series.iloc[-1]) else 2.5

        still_open = []
        for tr in open_trades:
            hi, lo = float(bar["high"]), float(bar["low"])
            exit_pnl = None
            if tr["direction"] == "BUY":
                if tr["be_r"] is not None and (not tr["rf"]) and (hi - tr["entry"]) / tr["sl_dist"] >= tr["be_r"]:
                    tr["rf"] = True
                    tr["sl"] = tr["be_px"]
                if lo <= tr["sl"]:
                    exit_pnl = (tr["sl"] - tr["entry"]) * tr["lots"] * 100.0
                elif hi >= tr["tp"]:
                    exit_pnl = (tr["tp"] - tr["entry"]) * tr["lots"] * 100.0
                elif tr["trail_mode"] == "H1_CHANDELIER":
                    tr["chand_best"] = max(tr["chand_best"], hi)
                    cand_sl = round(tr["chand_best"] - 2.8 * cur_atr, 2)
                    if cand_sl > tr["sl"] and cand_sl < float(bar["close"]):
                        tr["sl"] = cand_sl
            else:
                if tr["be_r"] is not None and (not tr["rf"]) and (tr["entry"] - lo) / tr["sl_dist"] >= tr["be_r"]:
                    tr["rf"] = True
                    tr["sl"] = tr["be_px"]
                if hi >= tr["sl"]:
                    exit_pnl = (tr["entry"] - tr["sl"]) * tr["lots"] * 100.0
                elif lo <= tr["tp"]:
                    exit_pnl = (tr["entry"] - tr["tp"]) * tr["lots"] * 100.0
                elif tr["trail_mode"] == "H1_CHANDELIER":
                    tr["chand_best"] = min(tr["chand_best"], lo)
                    cand_sl = round(tr["chand_best"] + 2.8 * cur_atr, 2)
                    if cand_sl < tr["sl"] and cand_sl > float(bar["close"]):
                        tr["sl"] = cand_sl

            if exit_pnl is not None:
                equity += exit_pnl
                peak_eq = max(peak_eq, equity)
                closed_trades += 1
                if exit_pnl > 0:
                    wins += 1
            else:
                still_open.append(tr)
        open_trades = still_open

        slice_h4 = _resample_ohlcv(slice_h1[slice_h1["close_time"] <= bar["close_time"]], "4h")
        slice_h4 = slice_h4[slice_h4["close_time"] <= bar["close_time"]]
        slice_d1 = _resample_ohlcv(slice_h1, "1D")
        slice_d1 = slice_d1[slice_d1["close_time"] <= bar["close_time"]]
        if len(slice_h4) < 35:
            continue

        mtf = {
            "H1": build_candle_features(slice_h1),
            "H4": build_candle_features(slice_h4),
        }
        if len(slice_d1) >= 22:
            mtf["D1"] = build_candle_features(slice_d1)

        sigs = strategy.evaluate_live_candle_signals(mtf, current_spread=0.25, now_utc=t_close)
        candidate_hits += len(sigs)
        for sig in sigs:
            dec = risk.evaluate_risk(
                signal=sig,
                active_positions=open_trades,
                equity=equity,
                current_spread=0.25,
                now_utc=t_close,
            )
            if dec.passed and dec.sizing is not None:
                open_trades.append({
                    "strat_id": sig.strat_id,
                    "direction": sig.direction,
                    "entry": sig.entry_price,
                    "sl": sig.initial_sl,
                    "tp": sig.tp_price,
                    "be_px": sig.break_even_price,
                    "be_r": sig.be_excursion_r,
                    "trail_mode": sig.trail_mode,
                    "chand_best": sig.entry_price,
                    "sl_dist": sig.stop_dist_usd,
                    "tp_r": sig.tp_r_mult,
                    "lots": dec.sizing.lots,
                    "risk_usd": dec.sizing.dollar_risk,
                    "is_risk_free": False,
                    "rf": False,
                })

    max_dd_pct = ((peak_eq - equity) / peak_eq * 100.0) if peak_eq > 0 else 0.0
    return {
        "profile": profile,
        "account_size": account_size,
        "final_equity": round(equity, 2),
        "closed_trades": closed_trades,
        "candidate_hits": candidate_hits,
        "win_rate_pct": round((wins / closed_trades * 100.0) if closed_trades else 0.0, 2),
        "end_dd_pct": round(max_dd_pct, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="AQ-Live Causal Engine Smoke Verification")
    parser.add_argument("--profile", type=str, default="GROWTH_MAX5", choices=["GROWTH_MAX5", "SAFE_MAX3"])
    parser.add_argument("--account-size", type=float, default=1000.0)
    args = parser.parse_args()

    res = run_aqlive_engine_smoke_replay(profile=args.profile, account_size=args.account_size)
    print("=" * 72)
    print(f"AETHER QUANT AQ-LIVE SMOKE VERIFICATION ({res['profile']} | ${res['account_size']:,.0f})")
    print("=" * 72)
    print(f"  Candidate Signals Fired: {res['candidate_hits']}")
    print(f"  Executed & Closed:       {res['closed_trades']} trades (WR: {res['win_rate_pct']:.1f}%)")
    print(f"  Final Equity:            ${res['final_equity']:,.2f} (End DD: {res['end_dd_pct']:.2f}%)")
    print("=" * 72)


if __name__ == "__main__":
    main()
