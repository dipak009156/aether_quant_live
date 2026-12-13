"""
backend/routes.py
-----------------
REST API routes and WebSocket streaming for Aether Quant AQ-Live Engine (`aether_quant_live`).
Exposes telemetry for live compounding ($1k+ PCT + H_C_HGB rscale), active positions,
trade ledgers, the 14-strategy AQ-Live catalog, and manual scan/close controls.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, PlainTextResponse

from config.settings import get_settings
from engine.audit_logger import get_audit_logger
from engine.catalog import AQ_LIVE_HYDROGEN_IDS, AQ_LIVE_OPT4_IDS, AQ_LIVE_STRATEGY_IDS, get_aqlive_definitions

router = APIRouter()

orchestrator = None
strategy_engine = None
risk_manager = None
position_tracker = None
mt5_client = None
mt5_executor = None


def init_routes(orch, strat, risk, tracker, client, executor):
    global orchestrator, strategy_engine, risk_manager, position_tracker, mt5_client, mt5_executor
    orchestrator = orch
    strategy_engine = strat
    risk_manager = risk
    position_tracker = tracker
    mt5_client = client
    mt5_executor = executor


@router.get("/api/status")
async def get_system_status() -> Dict[str, Any]:
    """Returns live AQ-Live account telemetry, compounding risk metrics, and preflight state."""
    now = datetime.now(timezone.utc)
    settings = (mt5_client.settings if mt5_client else None) or get_settings()
    preset = settings.profile_preset()
    acc = mt5_client.refresh_account_info() if mt5_client else {}
    default_bal = float(settings.LIVE_ACCOUNT_SIZE)
    bal = float(acc.get("balance", default_bal))
    eq = float(acc.get("equity", default_bal))
    mg = float(acc.get("margin", 0.0))
    f_mg = float(acc.get("free_margin", eq))
    m_level = round((eq / mg * 100.0), 2) if mg > 0 else 0.0

    profile = {
        "login": acc.get("login", 0),
        "server": acc.get("server", "Simulation"),
        "balance": bal,
        "equity": eq,
        "margin": mg,
        "free_margin": f_mg,
        "margin_level_pct": m_level,
        "currency": acc.get("currency", "USD"),
        "leverage": acc.get("leverage", 100),
        "floating_pnl": round(eq - bal, 2),
    }

    daily_loss_usd = daily_loss_pct = peak_dd_usd = peak_dd_pct = 0.0
    if position_tracker and eq > 0:
        daily_loss_usd, daily_loss_pct, peak_dd_usd, peak_dd_pct = position_tracker.get_drawdown_stats(eq, now)

    day_start_eq = (
        position_tracker.day_start_equity
        if (position_tracker and position_tracker.day_start_equity > 0)
        else eq
    )
    next_cash_risk = round(max(0.0, eq) * (settings.LIVE_RISK_PCT / 100.0), 2)
    consec_losses = position_tracker.consec_losses if position_tracker else 0

    risk_profile = {
        "model_name": settings.MODEL_NAME,
        "account_type": settings.ACCOUNT_TYPE,
        "live_profile": settings.LIVE_PROFILE,
        "live_profile_label": preset["label"],
        "backtest_id": preset["backtest_id"],
        "live_account_size": settings.LIVE_ACCOUNT_SIZE,
        "live_risk_pct": settings.LIVE_RISK_PCT,
        "portfolio_model": f"AQ_LIVE_{settings.LIVE_PROFILE}_{preset['backtest_id']}",
        "total_strategies": len(AQ_LIVE_STRATEGY_IDS),
        "active_strategies_count": len(AQ_LIVE_STRATEGY_IDS),
        "opt4_count": len(AQ_LIVE_OPT4_IDS),
        "hydrogen_count": len(AQ_LIVE_HYDROGEN_IDS),
        "exit_mode": settings.EXIT_MODE,
        "be_excursion_r": settings.BE_EXCURSION_R,
        "be_buffer_usd": settings.BE_BUFFER_USD,
        "tp_r_multiplier": settings.TP_R_MULTIPLIER,
        "chandelier_atr_mult": settings.CHANDELIER_ATR_MULT,
        "allow_pyramiding": settings.ALLOW_PYRAMIDING,
        "allow_hedging": settings.ALLOW_HEDGING,
        "min_lot_floor": settings.MIN_LOT_FLOOR,
        "opt4_priority_first": settings.OPT4_PRIORITY_FIRST,
        "opt4_wed_ny_blackout": settings.OPT4_WED_NY_BLACKOUT,
        "max_open_positions": settings.MAX_OPEN_POSITIONS,
        "max_same_dir_positions": settings.MAX_SAME_DIR_POSITIONS,
        "total_concurrency_slots": settings.MAX_OPEN_POSITIONS,
        "max_spread_usd": settings.MAX_SPREAD_USD,
        "min_stop_dist_usd": settings.MIN_STOP_DIST_USD,
        "max_stop_dist_usd": settings.MAX_STOP_DIST_USD,
        "consecutive_losses": consec_losses,
        "mode": f"AQ_LIVE_{settings.LIVE_PROFILE}",
        "cash_at_risk_next_trade": next_cash_risk,
        "day_start_equity": round(day_start_eq, 2),
        "peak_equity": round(position_tracker.peak_equity, 2) if position_tracker else round(eq, 2),
        "daily_loss_usd": round(daily_loss_usd, 2),
        "daily_loss_pct": round(daily_loss_pct, 2),
        "peak_dd_usd": round(peak_dd_usd, 2),
        "peak_dd_pct": round(peak_dd_pct, 2),
    }

    preflight = {
        "timestamp_utc": now.isoformat(),
        "overall_status": "READY" if (orchestrator and orchestrator.is_running) else "PAUSED",
        "mt5": {
            "status": "CONNECTED" if (mt5_client and mt5_client.is_connected) else "SIMULATED",
            "login": acc.get("login", 0),
            "server": acc.get("server", ""),
        },
        "database": {
            "status": "OPTIMAL",
            "ledger_rows": len(position_tracker.get_trade_history(limit=5000)) if position_tracker else 0,
        },
        "backend": {
            "status": "ONLINE" if (orchestrator and orchestrator.is_running) else "PAUSED",
            "is_running": orchestrator.is_running if orchestrator else False,
        },
    }

    return {
        "status": "ONLINE" if (orchestrator and orchestrator.is_running) else "PAUSED",
        "timestamp_utc": now.isoformat(),
        "day_of_week": now.strftime("%A"),
        "mt5_connected": mt5_client.is_connected if mt5_client else False,
        "mt5_mode": "SIMULATION" if (mt5_client and mt5_client.is_simulated) else "LIVE_MT5",
        "account": profile,
        "risk_profile": risk_profile,
        "has_active_trade": position_tracker.has_active_position() if position_tracker else False,
        "last_candle_eval": orchestrator.last_candle_eval_time.isoformat() if (orchestrator and orchestrator.last_candle_eval_time) else None,
        "preflight_health": preflight,
        "last_evaluation": orchestrator.last_evaluation if orchestrator else None,
    }


@router.get("/api/system-health")
async def get_system_health() -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    mt5_ok = bool(mt5_client and mt5_client.is_connected)
    cron_ok = bool(orchestrator and orchestrator.is_running)
    settings = (mt5_client.settings if mt5_client else None) or get_settings()
    open_cnt = len(position_tracker.active_positions) if position_tracker else 0

    return {
        "overall_status": "READY" if (cron_ok and mt5_ok) else "DEGRADED",
        "model": settings.MODEL_NAME,
        "live_profile": settings.LIVE_PROFILE,
        "active_strategies": len(AQ_LIVE_STRATEGY_IDS),
        "mt5_connected": mt5_ok,
        "mt5_mode": "SIMULATION" if (mt5_client and mt5_client.is_simulated) else "LIVE_MT5",
        "cron_running": cron_ok,
        "timestamp_utc": now.isoformat(),
        "checks": {
            "mt5_bridge": "OK" if mt5_ok else "OFFLINE",
            "h1_h4_scheduler": "OK" if cron_ok else "PAUSED",
            "compounding_risk": f"{settings.LIVE_RISK_PCT:.2f}% / trade (0.01 floor)",
            "concurrency": f"{open_cnt}/{settings.MAX_OPEN_POSITIONS} Open | Max {settings.MAX_SAME_DIR_POSITIONS}/Dir",
            "hedging_mode": "ENABLED (Opposite Dir Allowed)",
        },
    }


@router.get("/api/health")
async def get_health() -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    bid, ask, spread = mt5_client.get_live_tick() if mt5_client else (0.0, 0.0, 0.0)
    acc = mt5_client.refresh_account_info() if mt5_client else {}
    return {
        "timestamp_utc": now.isoformat(),
        "overall_status": "OPERATIONAL",
        "model": "AQ_LIVE",
        "mt5": {
            "status": "CONNECTED" if (mt5_client and mt5_client.is_connected) else "SIMULATED",
            "login": acc.get("login", 0),
            "server": acc.get("server", ""),
            "symbol": mt5_client.settings.SYMBOL if mt5_client else "XAUUSD",
        },
        "market_feed": {"bid": bid, "ask": ask, "spread_usd": spread},
        "backend": {
            "status": "ONLINE" if (orchestrator and orchestrator.is_running) else "PAUSED",
            "is_running": orchestrator.is_running if orchestrator else False,
        },
    }


@router.get("/api/market")
async def get_market_data() -> Dict[str, Any]:
    bid, ask, spread = mt5_client.get_live_tick() if mt5_client else (0.0, 0.0, 0.0)
    return {
        "symbol": mt5_client.settings.SYMBOL if mt5_client else "XAUUSD",
        "bid": round(bid, 2),
        "ask": round(ask, 2),
        "spread_usd": round(spread, 2),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/api/evaluation-latest")
async def get_latest_evaluation() -> Dict[str, Any]:
    if orchestrator and orchestrator.last_evaluation:
        return orchestrator.last_evaluation
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": "AQ_LIVE",
        "decision": "WAITING",
        "reason_code": "AWAITING_CANDLE_CLOSE",
        "reason_detail": "Waiting for first closed H1/H4 bar evaluation or manual scan.",
        "candidate_count": 0,
        "candidates": [],
        "diagnostics": {},
    }


@router.get("/api/eval-history")
async def get_eval_history(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    records = get_audit_logger().get_evaluations_json_history(limit=limit)
    if not records and orchestrator and orchestrator.evaluation_history:
        items = list(orchestrator.evaluation_history)
        return items[-limit:] if (limit and limit > 0) else items
    return records


@router.get("/api/logs", response_class=PlainTextResponse)
async def get_all_logs(lines: Optional[int] = None):
    return get_audit_logger().get_full_text_log(max_lines=lines)


@router.get("/api/logs/download", response_class=PlainTextResponse)
async def download_all_logs():
    content = get_audit_logger().get_full_text_log(max_lines=None)
    headers = {"Content-Disposition": 'attachment; filename="aether_live_audit_logs.txt"'}
    return PlainTextResponse(content=content, headers=headers)


@router.get("/logs", response_class=HTMLResponse)
async def view_logs_terminal():
    log_text = (
        get_audit_logger()
        .get_full_text_log(max_lines=2000)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8" />
        <title>AETHER QUANT AQ-LIVE // AUDIT LOGS</title>
        <style>
            body {{ background-color: #06090e; color: #cbd5e1; font-family: 'Consolas', monospace; padding: 24px; margin: 0; font-size: 13px; line-height: 1.5; }}
            .header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #1e293b; padding-bottom: 16px; margin-bottom: 16px; }}
            h1 {{ font-size: 16px; color: #38bdf8; margin: 0; }}
            .btn {{ background: #1e293b; color: #f8fafc; border: 1px solid #334155; padding: 6px 14px; text-decoration: none; border-radius: 6px; font-size: 12px; }}
            pre {{ white-space: pre-wrap; word-break: break-word; background: #0c121e; border: 1px solid #1e293b; padding: 16px; border-radius: 8px; max-height: 85vh; overflow-y: auto; }}
        </style>
    </head>
    <body>
        <div class="header">
            <h1>AETHER QUANT AQ-LIVE // PERSISTENT 14-BOT AUDIT LEDGER</h1>
            <div>
                <a class="btn" href="/api/logs/download">Download Logs (.txt)</a>
                <a class="btn" href="/">Back to Cockpit</a>
            </div>
        </div>
        <pre>{log_text}</pre>
    </body>
    </html>
    """
    return HTMLResponse(content=html)


@router.get("/api/positions")
async def get_active_positions() -> Dict[str, Any]:
    if not position_tracker or not position_tracker.has_active_position():
        return {"has_position": False, "position": None, "active_positions": [], "count": 0}

    active_raw = position_tracker.get_active_positions_list()
    bid, ask, _ = mt5_client.get_live_tick() if mt5_client else (0.0, 0.0, 0.0)
    contract_size = float(getattr(getattr(mt5_client, "settings", None), "CONTRACT_SIZE", 100.0))

    pos_dicts = []
    for pos in active_raw:
        direction = pos.get("direction", "BUY")
        cur_px = bid if direction == "BUY" else ask
        r_unit = float(pos.get("stop_dist_usd", 0.0) or 0.0)
        entry_p = float(pos.get("entry_price", 0.0) or 0.0)
        if cur_px <= 0:
            cur_px = entry_p
        floating_dist = (cur_px - entry_p) if direction == "BUY" else (entry_p - cur_px)
        floating_r = (floating_dist / r_unit) if r_unit > 0 else 0.0
        lots = float(pos.get("lots", 0.01) or 0.01)
        initial_lots = float(pos.get("initial_lots", lots) or lots)
        floating_pnl_usd = round(floating_dist * lots * contract_size, 2)
        tp_px = float(pos.get("tp_price", 0.0) or 0.0)
        be_px = float(pos.get("break_even_price", 0.0) or 0.0)
        is_rf = bool(pos.get("is_risk_free", False))

        pos_dicts.append({
            "position_id": pos.get("position_id", ""),
            "ticket_id": pos.get("ticket_id", 0),
            "strat_id": pos.get("strat_id", ""),
            "strat_name": pos.get("strat_name", ""),
            "tf": pos.get("tf", "H1"),
            "symbol": pos.get("symbol", "XAUUSD"),
            "direction": direction,
            "entry_time": pos.get("entry_time", ""),
            "entry_price": float(entry_p),
            "current_price": float(cur_px),
            "initial_sl": float(pos.get("initial_sl", 0.0) or 0.0),
            "current_sl": float(pos.get("current_sl", 0.0) or 0.0),
            "tp_price": float(tp_px),
            "break_even_price": float(be_px),
            "be_excursion_r": pos.get("be_excursion_r", None),
            "trail_mode": pos.get("trail_mode", None),
            "trail_atr_mult": pos.get("trail_atr_mult", None),
            "chand_best": pos.get("chand_best", None),
            "rscale": float(pos.get("rscale", 1.0) or 1.0),
            "stop_distance_usd": float(r_unit),
            "lots": float(lots),
            "initial_lots": float(initial_lots),
            "total_lots": float(initial_lots),
            "is_risk_free": is_rf,
            "is_free_rolling": is_rf,
            "be_sl_modified": is_rf,
            "peak_r": float(pos.get("peak_r", 0.0) or 0.0),
            "floating_r": round(float(floating_r), 2),
            "floating_pnl_usd": float(floating_pnl_usd),
            "realized_r": 0.0,
            "realized_pnl_usd": float(floating_pnl_usd),
            "state": pos.get("status", "OPEN"),
            "status": pos.get("status", "OPEN"),
        })

    return {
        "has_position": len(pos_dicts) > 0,
        "position": pos_dicts[0] if pos_dicts else None,
        "active_positions": pos_dicts,
        "count": len(pos_dicts),
    }


@router.get("/api/trades")
async def get_trade_ledger() -> List[Dict[str, Any]]:
    if position_tracker:
        return position_tracker.get_trade_history(limit=500)
    return []


@router.get("/api/performance")
async def get_performance_summary() -> Dict[str, Any]:
    if position_tracker:
        return position_tracker.get_performance_summary()
    return {}


@router.get("/api/strategies")
async def get_portfolio_strategies() -> Dict[str, Any]:
    """Returns the locked 14-strategy AQ-Live catalog and concurrency rules."""
    settings = (mt5_client.settings if mt5_client else None) or get_settings()
    preset = settings.profile_preset()
    strats = get_aqlive_definitions(settings.LIVE_PROFILE)
    return {
        "model_name": settings.MODEL_NAME,
        "account_type": settings.ACCOUNT_TYPE,
        "live_profile": settings.LIVE_PROFILE,
        "live_profile_label": preset["label"],
        "backtest_id": preset["backtest_id"],
        "count": len(strats),
        "opt4_count": len(AQ_LIVE_OPT4_IDS),
        "hydrogen_count": len(AQ_LIVE_HYDROGEN_IDS),
        "portfolio_model": f"AQ_LIVE_{settings.LIVE_PROFILE}_{preset['backtest_id']}",
        "exit_mode": settings.EXIT_MODE,
        "allow_pyramiding": settings.ALLOW_PYRAMIDING,
        "allow_hedging": settings.ALLOW_HEDGING,
        "macro_anchor": "C5: D1 EMA8/21 + H4 EMA50 + Micro Guard | C3 Live Hygiene: SL<=0.85%, Drop 02 UTC open, Streak<5 | H_C_HGB: Frozen ML Meta-Filter | Opt4: Funded-Shield",
        "concurrency_limit": settings.MAX_OPEN_POSITIONS,
        "max_same_dir_positions": settings.MAX_SAME_DIR_POSITIONS,
        "re_entry_engine": "Opt4/S160 (+1.5R BE) | S076-V01 (+1.25R BE) | Opt4 1.25x TP | HYD5_CHAND 2.8x ATR | C5 Fixed SL/TP",
        "risk_rules": (
            f"{settings.LIVE_RISK_PCT:.2f}% Risk * rscale | 0.01 Min-Lot Floor | "
            f"Max {settings.MAX_OPEN_POSITIONS} Open / {settings.MAX_SAME_DIR_POSITIONS} Same-Dir | Hedging ON"
        ),
        "strategies": strats,
    }


@router.post("/api/scan-now")
async def trigger_manual_eval() -> Dict[str, Any]:
    if not orchestrator:
        raise HTTPException(status_code=503, detail="Orchestrator not initialized")
    sig = await orchestrator.evaluate_bar_close(only_newly_closed=False)
    return {
        "triggered": True,
        "signal_generated": sig is not None,
        "signal": sig.__dict__ if sig else None,
        "evaluation": orchestrator.last_evaluation,
    }


@router.post("/api/close-position")
async def force_market_close() -> Dict[str, Any]:
    if not position_tracker or not position_tracker.has_active_position():
        return {"closed": False, "message": "No active position to close"}
    for t_id in list(position_tracker.active_positions.keys()):
        if mt5_executor:
            mt5_executor.close_ticket_market(t_id, reason="MANUAL_COCKPIT")
    open_tickets = mt5_client.get_open_tickets(magic=mt5_client.settings.MT5_MAGIC) if mt5_client else set()
    position_tracker.reconcile_positions(open_tickets if open_tickets is not None else set())
    return {"closed": True, "message": "Closed active position(s)"}


class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: str):
        for connection in list(self.active_connections):
            try:
                await connection.send_text(message)
            except Exception:
                self.disconnect(connection)


manager = ConnectionManager()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    import asyncio
    await manager.connect(websocket)
    try:
        while True:
            bid, ask, spread = mt5_client.get_live_tick() if mt5_client else (2650.0, 2650.25, 0.25)
            pos_res = await get_active_positions()
            acc = mt5_client.refresh_account_info() if mt5_client else {}
            settings = (mt5_client.settings if mt5_client else None) or get_settings()
            eq = acc.get("equity", settings.LIVE_ACCOUNT_SIZE)
            payload = {
                "type": "TICK_UPDATE",
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "bid": bid,
                "ask": ask,
                "spread": round(spread, 2),
                "has_position": pos_res.get("has_position", False),
                "position_count": pos_res.get("count", 0),
                "position": pos_res.get("position", None),
                "active_positions": pos_res.get("active_positions", []),
                "equity": eq,
                "floating_pnl": round(eq - acc.get("balance", eq), 2),
                "day_of_week": datetime.now(timezone.utc).strftime("%A"),
            }
            await websocket.send_text(json.dumps(payload))
            await asyncio.sleep(0.5)
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)
