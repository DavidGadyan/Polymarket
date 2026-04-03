from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class LeaderTrade:
    trade_id: str
    wallet: str
    side: str
    asset_id: str
    condition_id: str
    outcome: str
    size: float
    price: float
    timestamp: int
    title: str = ""
    slug: str = ""
    event_slug: str = ""
    transaction_hash: str = ""

    @property
    def notional_usdc(self) -> float:
        return round(self.size * self.price, 6)


@dataclass(slots=True)
class ExecutionRequest:
    source: str
    side: str
    asset_id: str
    amount_usdc: float
    limit_price: float | None = None
    size_shares: float | None = None
    outcome: str = ""
    market_id: str = ""
    title: str = ""
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RiskDecision:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    current_exposure_usdc: float = 0.0
    projected_exposure_usdc: float = 0.0
    projected_daily_spend_usdc: float = 0.0


@dataclass(slots=True)
class ActionRecord:
    timestamp: str
    status: str
    source: str
    asset_id: str
    side: str
    amount_usdc: float
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
