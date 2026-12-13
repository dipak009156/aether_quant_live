"""
backend/server.py
-----------------
FastAPI application server for Aether Quant AQ-Live 14-Bot Personal Engine.
Hosts the REST API, WebSocket streams, and serves the frontend dashboard.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from config.settings import get_settings
from engine.strategy import StrategyEngine
from engine.risk_manager import RiskManager
from engine.position_tracker import PositionTracker
from mt5.client import get_mt5_client
from mt5.executor import MT5Executor
from backend.cron_service import CronOrchestrator
from backend.routes import router, init_routes

logger = logging.getLogger("aether_quant.server")

settings = get_settings()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup (refresh Settings dynamically so ACCOUNT_TYPE switches apply cleanly)
    active_settings = get_settings()
    app.title = active_settings.APP_NAME
    logger.info(f"🚀 Launching {active_settings.APP_NAME} Engine & API Server [{active_settings.ACCOUNT_TYPE}]...")
    client = get_mt5_client(active_settings)
    client.connect()

    strategy = StrategyEngine(active_settings)
    risk = RiskManager(active_settings)
    executor = MT5Executor(client, active_settings)
    tracker = PositionTracker(active_settings, executor=executor, client=client)

    orchestrator = CronOrchestrator(
        strategy_engine=strategy,
        risk_manager=risk,
        position_tracker=tracker,
        mt5_client=client,
        mt5_executor=executor,
        settings=active_settings
    )

    init_routes(orchestrator, strategy, risk, tracker, client, executor)
    await orchestrator.start()

    try:
        from engine.audit_logger import get_audit_logger
        get_audit_logger().log_system_event(
            "SYSTEM_STARTUP",
            f"{active_settings.APP_NAME} initialized | AccountType: {active_settings.ACCOUNT_TYPE} | Symbol: {active_settings.SYMBOL} | Magic: {active_settings.MT5_MAGIC} | Mode: {'Simulated' if client.is_simulated else 'Live MT5'}"
        )
    except Exception as e_log:
        logger.error(f"Error logging startup: {e_log}")

    yield

    # Shutdown
    logger.info("Stopping Aether Quant AQ-Live Engine...")
    try:
        from engine.audit_logger import get_audit_logger
        get_audit_logger().log_system_event("SYSTEM_SHUTDOWN", "Engine gracefully stopped.")
    except Exception:
        pass
    await orchestrator.stop()
    client.shutdown()

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Locked AQ-Live 14-Bot Personal Compounding XAUUSD Execution System",
    lifespan=lifespan
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Attach API routes
app.include_router(router)

# Mount frontend static files
frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
dist_dir = frontend_dir / "dist"
assets_dir = dist_dir / "assets"
assets_dir.mkdir(parents=True, exist_ok=True)

app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

@app.get("/favicon.ico", include_in_schema=False)
async def serve_favicon():
    fav_path = dist_dir / "favicon.ico"
    if fav_path.exists():
        return FileResponse(str(fav_path))
    from fastapi.responses import Response
    return Response(status_code=204)

@app.get("/")
@app.get("/{full_path:path}", include_in_schema=False)
async def serve_dashboard(full_path: str = ""):
    # If looking for an unknown API route, let 404 handle it
    if full_path.startswith("api/") or full_path == "api":
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="API endpoint not found")

    headers = {"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"}
    if (dist_dir / "index.html").exists():
        return FileResponse(str(dist_dir / "index.html"), headers=headers)
    return FileResponse(str(frontend_dir / "index.html"), headers=headers)

