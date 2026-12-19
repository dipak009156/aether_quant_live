"""
config/settings.py
------------------
Locked AQ-Live 14-Bot Personal Compounding Configuration:
  - 4 AQ42 Opt4 Funded-Shield Strategies (+1.5R BE, 1.25x Scaled TP, Opt4 Blackouts)
  - 10 Hydrogen C5 Growth Strategies (D1/H4 Macro + Micro Guard, H_C_HGB rscale, HYD5_CHANDELIER, S160 +1.5R BE, S076-V01 +1.25R BE)

Profiles:
  - GROWTH_MAX5 (default, C5G_PLUS_OPT4_FUND_M5): Max 5 Open / Max 3 Same-Dir, 10-Bot C5G first
  - SAFE_MAX3   (C5G_OPT4_FUND_FIRST):          Max 3 Open / Max 2 Same-Dir, Opt4 Funded-Shield first
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from pydantic import BaseModel, ConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        env_file = BASE_DIR / ".env.example"
    load_dotenv(env_file, override=False)
except ImportError:
    pass


LIVE_PROFILE_PRESETS: Dict[str, Dict[str, Any]] = {
    "GROWTH_MAX5": {
        "id": "GROWTH_MAX5",
        "backtest_id": "C5G_PLUS_OPT4_FUND_M5",
        "label": "10-Bot C5G + Opt4 Funded-Shield (Max 5 Open)",
        "max_open": 5,
        "max_same_dir": 3,
        "opt4_first": False,
    },
    "SAFE_MAX3": {
        "id": "SAFE_MAX3",
        "backtest_id": "C5G_OPT4_FUND_FIRST",
        "label": "Opt4 Funded-Shield First + 10-Bot C5G (Max 3 Open)",
        "max_open": 3,
        "max_same_dir": 2,
        "opt4_first": True,
    },
}


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Locked Live Identification
    ACCOUNT_TYPE: str = "LIVE"
    MODEL_NAME: str = "AQ_LIVE"
    APP_NAME: str = "Aether Quant AQ-Live — 14-Bot Personal Engine"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "production"
    DEBUG: bool = False

    # Server Connection (distinct port 8081 from AQ-funded 8080)
    HOST: str = "0.0.0.0"
    PORT: int = 8081
    CORS_ORIGINS: list[str] = [
        "http://localhost:3001",
        "http://localhost:5173",
        "http://127.0.0.1:8081",
        "http://localhost:8081",
    ]

    # Telegram Notifications & Command Bot
    TELEGRAM_ENABLED: bool = True
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    TELEGRAM_NOTIFY_SIGNALS: bool = True
    TELEGRAM_NOTIFY_BE: bool = True
    TELEGRAM_NOTIFY_TRAIL: bool = True
    TELEGRAM_NOTIFY_CLOSURES: bool = True
    TELEGRAM_COMMAND_LISTENER: bool = True
    TELEGRAM_MORNING_PING_ENABLED: bool = True
    TELEGRAM_MORNING_PING_HOUR_IST: int = 8
    TELEGRAM_MORNING_PING_MINUTE_IST: int = 0

    # Market & Broker Contract Specs
    SYMBOL: str = "XAUUSD"
    CONTRACT_SIZE: float = 100.0
    MIN_LOT: float = 0.01
    MAX_LOT: float = 50.0
    LOT_STEP: float = 0.01

    # Signal & Macro Feed Scoping
    SIGNAL_TIMEFRAMES: list[str] = ["H1", "H4"]
    MACRO_TIMEFRAME: str = "H4"

    # Exit Rules (Opt4 vs Hydrogen C5)
    EXIT_MODE: str = "OPT4_SHIELD_PLUS_C5_CHANDELIER"
    BE_EXCURSION_R: float = 1.5
    BE_BUFFER_USD: float = 0.20
    TP_R_MULTIPLIER: float = 1.25
    CHANDELIER_ATR_MULT: float = 2.8

    # Live Risk & Portfolio Concurrency
    LIVE_PROFILE: str = "GROWTH_MAX5"       # "GROWTH_MAX5" | "SAFE_MAX3"
    LIVE_ACCOUNT_SIZE: float = 1000.0
    LIVE_RISK_PCT: float = 1.50
    RISK_PERCENT_PER_TRADE: float = 1.50
    MIN_LOT_FLOOR: bool = True
    ALLOW_PYRAMIDING: bool = False
    ALLOW_HEDGING: bool = True
    MAX_OPEN_POSITIONS: int = 5
    MAX_SAME_DIR_POSITIONS: int = 3
    OPT4_PRIORITY_FIRST: bool = False
    OPT4_WED_NY_BLACKOUT: bool = True

    # Signal Execution Hygiene Guards (incl. C3_DH02_S5_SL085 Live Portfolio Filter)
    MAX_SPREAD_USD: float = 0.35
    MAX_STOP_DIST_USD: float = 60.00
    MAX_STOP_DIST_PCT: float = 0.85         # Price-normalized SL cap (% of entry price)
    MIN_STOP_DIST_USD: float = 0.10
    LIVE_DEAD_OPEN_HOURS_UTC: Tuple[int, ...] = (2,)  # Closed H1 open hour 02:00 UTC -> 03:00 UTC eval
    LIVE_MAX_CONSEC_SAME_COLOR: int = 5     # Block chasing after >=5 same-color closed H1 bars

    # MetaTrader 5 Connection (distinct magic 430043 from AQ-funded 420042)
    MT5_ENABLED: bool = True
    MT5_PATH: str = ""
    MT5_LOGIN: int = 0
    MT5_PASSWORD: str = ""
    MT5_SERVER: str = ""
    MT5_MAGIC: int = 430043
    MT5_SLIPPAGE_POINTS: int = 50
    MT5_SERVER_UTC_OFFSET_HOURS: Optional[float] = None  # None = auto-detect from live ticks/bars

    # Loop Timings
    TICK_MONITOR_INTERVAL_MS: int = 50
    CANDLE_SYNC_OFFSET_SEC: float = 1.5

    # Directories & Artifacts
    LOG_DIR: Path = BASE_DIR / "logs"
    DATA_DIR: Path = BASE_DIR / "data"
    MODEL_PATH: Path = BASE_DIR / "engine" / "models" / "h_c_hgb.joblib"

    def is_funded_mode(self) -> bool:
        return False

    def profile_preset(self) -> Dict[str, Any]:
        return LIVE_PROFILE_PRESETS[self.LIVE_PROFILE]

    def model_post_init(self, __context) -> None:
        self.ACCOUNT_TYPE = "LIVE"
        self.MODEL_NAME = "AQ_LIVE"
        self.EXIT_MODE = "OPT4_SHIELD_PLUS_C5_CHANDELIER"
        self.SIGNAL_TIMEFRAMES = ["H1", "H4"]
        self.ALLOW_PYRAMIDING = False
        self.ALLOW_HEDGING = True

        prof = str(self.LIVE_PROFILE or "GROWTH_MAX5").strip().upper()
        if prof not in LIVE_PROFILE_PRESETS:
            prof = "GROWTH_MAX5"
        self.LIVE_PROFILE = prof
        preset = LIVE_PROFILE_PRESETS[prof]

        self.MAX_OPEN_POSITIONS = int(preset["max_open"])
        self.MAX_SAME_DIR_POSITIONS = int(preset["max_same_dir"])
        self.OPT4_PRIORITY_FIRST = bool(preset["opt4_first"])

        acct = float(self.LIVE_ACCOUNT_SIZE or 1000.0)
        self.LIVE_ACCOUNT_SIZE = max(100.0, acct)

        risk_pct = float(self.LIVE_RISK_PCT or 1.50)
        self.LIVE_RISK_PCT = max(0.10, min(5.00, risk_pct))
        self.RISK_PERCENT_PER_TRADE = self.LIVE_RISK_PCT

        self.MIN_STOP_DIST_USD = max(0.05, float(self.MIN_STOP_DIST_USD or 0.10))
        self.MAX_STOP_DIST_USD = max(self.MIN_STOP_DIST_USD + 1.0, float(self.MAX_STOP_DIST_USD or 60.0))
        self.MAX_SPREAD_USD = max(0.05, float(self.MAX_SPREAD_USD or 0.35))
        self.BE_EXCURSION_R = 1.5
        self.BE_BUFFER_USD = 0.20
        self.TP_R_MULTIPLIER = 1.25
        self.CHANDELIER_ATR_MULT = 2.8

        self.APP_NAME = f"Aether Quant AQ-Live — {prof} ({self.LIVE_RISK_PCT:.2f}% Risk)"


@lru_cache()
def get_settings() -> Settings:
    """Returns cached Settings singleton populated from AQ-Live `.env` keys."""
    return Settings(
        LIVE_PROFILE=os.getenv("LIVE_PROFILE", "GROWTH_MAX5"),
        LIVE_ACCOUNT_SIZE=float(os.getenv("LIVE_ACCOUNT_SIZE", "1000.0")),
        LIVE_RISK_PCT=float(os.getenv("LIVE_RISK_PCT", "1.50")),
        MIN_LOT_FLOOR=os.getenv("MIN_LOT_FLOOR", "true").lower() in ("true", "1", "yes"),
        OPT4_WED_NY_BLACKOUT=os.getenv("OPT4_WED_NY_BLACKOUT", "true").lower() in ("true", "1", "yes"),
        MAX_SPREAD_USD=float(os.getenv("MAX_SPREAD_USD", "0.35")),
        MAX_STOP_DIST_USD=float(os.getenv("MAX_STOP_DIST_USD", "60.00")),
        MIN_STOP_DIST_USD=float(os.getenv("MIN_STOP_DIST_USD", "0.10")),
        BE_EXCURSION_R=float(os.getenv("BE_EXCURSION_R", "1.5")),
        BE_BUFFER_USD=float(os.getenv("BE_BUFFER_USD", "0.20")),
        TP_R_MULTIPLIER=float(os.getenv("TP_R_MULTIPLIER", "1.25")),
        CHANDELIER_ATR_MULT=float(os.getenv("CHANDELIER_ATR_MULT", "2.8")),
        SYMBOL=os.getenv("SYMBOL", "XAUUSD"),
        MT5_ENABLED=os.getenv("MT5_ENABLED", "true").lower() in ("true", "1", "yes"),
        MT5_LOGIN=int(os.getenv("MT5_LOGIN", "0")),
        MT5_PASSWORD=os.getenv("MT5_PASSWORD", ""),
        MT5_SERVER=os.getenv("MT5_SERVER", ""),
        MT5_PATH=os.getenv("MT5_PATH", ""),
        MT5_MAGIC=int(os.getenv("MT5_MAGIC", "430043")),
        MT5_SLIPPAGE_POINTS=int(os.getenv("MT5_SLIPPAGE_POINTS", "50")),
        MT5_SERVER_UTC_OFFSET_HOURS=(
            float(os.getenv("MT5_SERVER_UTC_OFFSET_HOURS"))
            if os.getenv("MT5_SERVER_UTC_OFFSET_HOURS", "").strip() != ""
            else None
        ),
        TICK_MONITOR_INTERVAL_MS=int(os.getenv("TICK_MONITOR_INTERVAL_MS", "50")),
        CANDLE_SYNC_OFFSET_SEC=float(os.getenv("CANDLE_SYNC_OFFSET_SEC", "1.5")),
        TELEGRAM_ENABLED=os.getenv("TELEGRAM_ENABLED", "true").lower() in ("true", "1", "yes"),
        TELEGRAM_BOT_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        TELEGRAM_CHAT_ID=os.getenv("TELEGRAM_CHAT_ID", ""),
        TELEGRAM_NOTIFY_SIGNALS=os.getenv("TELEGRAM_NOTIFY_SIGNALS", "true").lower() in ("true", "1", "yes"),
        TELEGRAM_NOTIFY_BE=os.getenv("TELEGRAM_NOTIFY_BE", "true").lower() in ("true", "1", "yes"),
        TELEGRAM_NOTIFY_TRAIL=os.getenv("TELEGRAM_NOTIFY_TRAIL", "true").lower() in ("true", "1", "yes"),
        TELEGRAM_NOTIFY_CLOSURES=os.getenv("TELEGRAM_NOTIFY_CLOSURES", "true").lower() in ("true", "1", "yes"),
        TELEGRAM_COMMAND_LISTENER=os.getenv("TELEGRAM_COMMAND_LISTENER", "true").lower() in ("true", "1", "yes"),
        HOST=os.getenv("HOST", "0.0.0.0"),
        PORT=int(os.getenv("PORT", "8081")),
    )
