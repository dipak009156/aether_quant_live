"""
cron/run_candle_eval.py
-----------------------
Standalone script invoked by system cron or Windows Task Scheduler shortly after each H1 bar close.
Updates closed-H1 Chandelier trailing stops, evaluates all 14 locked AQ-Live strategies
across H1/H4/D1 closed bars, enforces Live concurrency/same-dir/PCT sizing rules,
and dispatches MT5 orders (or simulation dry-run).
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.cron_service import CronOrchestrator
from config.settings import get_settings
from engine.position_tracker import PositionTracker
from engine.risk_manager import RiskManager
from engine.strategy import StrategyEngine
from mt5.client import get_mt5_client
from mt5.executor import MT5Executor


async def main() -> None:
    print("=" * 72)
    print("AETHER QUANT AQ-LIVE: CLOSED-CANDLE EVALUATION (14 LOCKED LIVE BOTS)")
    print("=" * 72)

    settings = get_settings()
    client = get_mt5_client(settings)
    client.connect()

    strategy = StrategyEngine(settings)
    risk = RiskManager(settings)
    executor = MT5Executor(client, settings)
    tracker = PositionTracker(settings, executor=executor, client=client)

    orchestrator = CronOrchestrator(
        strategy_engine=strategy,
        risk_manager=risk,
        position_tracker=tracker,
        mt5_client=client,
        mt5_executor=executor,
        settings=settings,
    )

    signal = await orchestrator.evaluate_bar_close(only_newly_closed=False)
    ev = orchestrator.last_evaluation or {}
    if signal:
        print(
            f"[EXECUTED] {signal.strat_id} ({signal.direction} {signal.tf}) @ {signal.entry_price} | "
            f"SL={signal.initial_sl} | TP={signal.tp_price} | rscale={signal.rscale} | "
            f"BE={signal.be_excursion_r} | Trail={signal.trail_mode}"
        )
    else:
        print(f"[NO TRADE] Decision={ev.get('decision')} | {ev.get('reason_code')}: {ev.get('reason_detail')}")


if __name__ == "__main__":
    asyncio.run(main())
