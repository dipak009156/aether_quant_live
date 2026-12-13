"""
engine/risk_manager.py
----------------------
AQ-Live Risk & Concurrency Gatekeeper (`aether_quant_live`):
  - Dynamic PCT compounding (`equity * LIVE_RISK_PCT / 100 * rscale`) with `MIN_LOT` (0.01) floor
  - Hedging ALLOWED (`ALLOW_HEDGING = True`), Pyramiding BLOCKED (`ALLOW_PYRAMIDING = False`)
  - Profile-controlled Concurrency Caps:
      * GROWTH_MAX5: Max 5 Open / Max 3 Same-Direction
      * SAFE_MAX3:   Max 3 Open / Max 2 Same-Direction
  - No Funded daily shield, no 3L/4h cooldown, no unprotected cap, no post-SL cooldown.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Any, Dict, Optional

from config.settings import Settings, get_settings
from engine.strategy import TradeSignal


@dataclass
class PositionSize:
    lots: float
    risk_budget: float
    dollar_risk: float
    risk_per_lot: float
    rscale: float = 1.0


@dataclass
class RiskDecision:
    passed: bool
    decision: str               # "APPROVED" | "REJECTED"
    reason_code: str
    reason_detail: str
    sizing: Optional[PositionSize] = None
    active_count: int = 0
    same_dir_count: int = 0


class RiskManager:
    """Evaluates concurrency caps, same-direction caps, hygiene checks, and PCT compounding sizing."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()

    @staticmethod
    def _to_utc(dt: Optional[datetime]) -> datetime:
        if dt is None:
            return datetime.now(timezone.utc)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)

    @staticmethod
    def _get_field(obj: Any, key: str, default: Any = None) -> Any:
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)

    def calculate_lots(
        self,
        equity: float,
        stop_dist_usd: float,
        rscale: float = 1.0,
    ) -> PositionSize:
        """Computes compounded lot size with optional 0.01 min-lot floor matching Live HybridSimConfig."""
        eff_rscale = max(0.1, float(rscale or 1.0))
        risk_budget = max(0.0, float(equity)) * (float(self.settings.LIVE_RISK_PCT) / 100.0) * eff_rscale
        rpl = max(float(stop_dist_usd) * float(self.settings.CONTRACT_SIZE), 1e-6)
        raw_lots = risk_budget / rpl

        step = float(self.settings.LOT_STEP)
        floored = math.floor(raw_lots / step) * step if step > 0 else raw_lots
        if self.settings.MIN_LOT_FLOOR:
            lots = max(float(self.settings.MIN_LOT), floored)
        else:
            lots = floored if floored >= float(self.settings.MIN_LOT) else 0.0
        lots = min(float(self.settings.MAX_LOT), round(lots, 2))
        dollar_risk = round(lots * float(self.settings.CONTRACT_SIZE) * float(stop_dist_usd), 2)

        return PositionSize(
            lots=lots,
            risk_budget=round(risk_budget, 2),
            dollar_risk=dollar_risk,
            risk_per_lot=round(rpl, 2),
            rscale=eff_rscale,
        )

    def _reject(self, code: str, detail: str, active_positions: list, same_dir_count: int = 0) -> RiskDecision:
        return RiskDecision(
            passed=False,
            decision="REJECTED",
            reason_code=code,
            reason_detail=detail,
            active_count=len(active_positions),
            same_dir_count=same_dir_count,
        )

    def evaluate_risk(
        self,
        signal: TradeSignal,
        active_positions: list,
        equity: float,
        current_spread: float,
        now_utc: Optional[datetime] = None,
        free_margin: Optional[float] = None,
    ) -> RiskDecision:
        """Enforces AQ-Live hygiene, hedging/same-dir/concurrency limits, and PCT sizing."""
        _ = self._to_utc(now_utc)
        _get = self._get_field
        sig_dir = str(signal.direction).upper()

        if signal.stop_dist_usd < float(self.settings.MIN_STOP_DIST_USD):
            return self._reject(
                "STOP_DIST_TOO_SMALL",
                f"Stop distance ${signal.stop_dist_usd:.2f} below ${self.settings.MIN_STOP_DIST_USD:.2f} floor",
                active_positions,
            )
        if signal.stop_dist_usd > float(self.settings.MAX_STOP_DIST_USD):
            return self._reject(
                "STOP_DIST_EXCEEDS_CAP",
                f"Stop distance ${signal.stop_dist_usd:.2f} exceeds ${self.settings.MAX_STOP_DIST_USD:.2f} cap",
                active_positions,
            )
        max_sl_pct = float(getattr(self.settings, "MAX_STOP_DIST_PCT", 0.0) or 0.0)
        if max_sl_pct > 0.0 and float(signal.entry_price or 0.0) > 0.0:
            pct_cap_usd = round(float(signal.entry_price) * (max_sl_pct / 100.0), 2)
            if signal.stop_dist_usd > pct_cap_usd:
                return self._reject(
                    "STOP_DIST_EXCEEDS_PCT_CAP",
                    f"Stop distance ${signal.stop_dist_usd:.2f} exceeds {max_sl_pct:.2f}% cap (${pct_cap_usd:.2f} @ ${signal.entry_price:.2f})",
                    active_positions,
                )
        if current_spread > float(self.settings.MAX_SPREAD_USD):
            return self._reject(
                "SPREAD_EXCEEDS_CAP",
                f"Spread ${current_spread:.2f} exceeds ${self.settings.MAX_SPREAD_USD:.2f} cap",
                active_positions,
            )

        for pos in active_positions:
            if (not self.settings.ALLOW_PYRAMIDING) and _get(pos, "strat_id") == signal.strat_id:
                return self._reject(
                    "STRATEGY_ALREADY_OPEN",
                    f"Strategy {signal.strat_id} already open (pyramiding disabled)",
                    active_positions,
                )

        max_open = int(self.settings.MAX_OPEN_POSITIONS)
        if len(active_positions) >= max_open:
            return self._reject(
                "CONCURRENCY_CAP_REACHED",
                f"Open positions limit reached ({len(active_positions)}/{max_open})",
                active_positions,
            )

        same_dir = sum(1 for p in active_positions if str(_get(p, "direction", "")).upper() == sig_dir)
        max_same_dir = int(self.settings.MAX_SAME_DIR_POSITIONS)
        if same_dir >= max_same_dir:
            return self._reject(
                "SAME_DIR_CAP_REACHED",
                f"{sig_dir} same-direction cap reached ({same_dir}/{max_same_dir})",
                active_positions,
                same_dir_count=same_dir,
            )

        rscale = float(getattr(signal, "rscale", 1.0) or 1.0)
        sizing = self.calculate_lots(equity=equity, stop_dist_usd=signal.stop_dist_usd, rscale=rscale)
        if sizing.lots <= 0.0:
            return self._reject(
                "ZERO_LOT_SIZE",
                f"Computed lot size is 0.0 for equity ${equity:,.2f}",
                active_positions,
                same_dir_count=same_dir,
            )

        # Approximate 100:1 margin guard when free_margin is explicitly monitored
        if free_margin is not None:
            est_margin = (float(signal.entry_price) * sizing.lots * float(self.settings.CONTRACT_SIZE)) / 100.0
            if est_margin > float(free_margin):
                return self._reject(
                    "INSUFFICIENT_FREE_MARGIN",
                    f"Required margin ~${est_margin:,.2f} exceeds free margin ${free_margin:,.2f}",
                    active_positions,
                    same_dir_count=same_dir,
                )

        return RiskDecision(
            passed=True,
            decision="APPROVED",
            reason_code="RISK_APPROVED",
            reason_detail=(
                f"[AQ-LIVE {self.settings.LIVE_PROFILE}] Approved {sizing.lots:.2f}L "
                f"(Risk {self.settings.LIVE_RISK_PCT:.2f}%*rscale={rscale:.2f} -> ${sizing.dollar_risk:.2f}, "
                f"Open {len(active_positions) + 1}/{max_open}, {sig_dir} {same_dir + 1}/{max_same_dir})"
            ),
            sizing=sizing,
            active_count=len(active_positions),
            same_dir_count=same_dir,
        )
