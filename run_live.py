"""
run_live.py
-----------
Master entry point for Aether Quant AQ-Live (14-Bot Personal Engine).
Starts the FastAPI server, mounts the React dashboard, initializes MT5,
and launches closed-bar H1/H4 scanning + 50ms Opt4 BE & H1 Chandelier trailing.

Usage:
    python run_live.py
    python run_live.py --port 8081 --host 0.0.0.0
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

AETHER_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(AETHER_ROOT))

import uvicorn
from config.settings import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Aether Quant AQ-Live 14-Bot Engine")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="Host interface to bind")
    parser.add_argument("--port", type=int, default=8081, help="Port to serve dashboard and API")
    parser.add_argument("--reload", action="store_true", help="Enable live auto-reload for dev")
    args = parser.parse_args()

    settings = get_settings()
    preset = settings.profile_preset()
    wed_str = "Opt4 Wed NY Block ON" if settings.OPT4_WED_NY_BLACKOUT else "Opt4 Wed NY Block OFF"

    print("=" * 84)
    print(f"AETHER QUANT AQ-LIVE // 14-BOT PERSONAL ENGINE ({settings.LIVE_PROFILE} | {preset['backtest_id']})")
    print("=" * 84)
    print(f"   Symbol: {settings.SYMBOL} (Gold) | Magic Number: {settings.MT5_MAGIC}")
    print("   Timeframes: H1 Closed Bars (13 bots) + H4 Closed Bars (HYD3_H4_OTF) | Macro: D1/H4")
    print("   Locked Strategies (14): 4 Opt4 Funded-Shield + 10 Hydrogen C5 Growth (incl. H_C_HGB, S160, S076-V01)")
    print(
        f"   Exits: Opt4/S160 +{settings.BE_EXCURSION_R:.1f}R BE | S076-V01 +1.25R BE (+${settings.BE_BUFFER_USD:.2f}) | Opt4 {settings.TP_R_MULTIPLIER:.2f}x TP | "
        f"HYD5_CHAND H1 {settings.CHANDELIER_ATR_MULT:.1f}x Trail | C5 Fixed SL/TP"
    )
    print(
        f"   Compounding Risk: {settings.LIVE_RISK_PCT:.2f}% Equity * rscale (0.01 Min-Lot Floor={'ON' if settings.MIN_LOT_FLOOR else 'OFF'}) | "
        f"Base ${settings.LIVE_ACCOUNT_SIZE:,.0f}"
    )
    print(
        f"   Concurrency: Max {settings.MAX_OPEN_POSITIONS} Open / Max {settings.MAX_SAME_DIR_POSITIONS} Same-Dir | "
        f"Hedging ON | Pyramiding OFF | {wed_str}"
    )
    print(f"   Cockpit URL: http://localhost:{args.port}")
    print(f"   Live Audit Logs: http://localhost:{args.port}/logs")
    print("=" * 84)

    uvicorn.run(
        "backend.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
