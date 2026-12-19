from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Direction(StrEnum):
    LONG = "long"
    SHORT = "short"


class Verdict(StrEnum):
    PASS = "pass"
    CAUTION = "caution"
    REJECT = "reject"
    INVALIDATED = "invalidated"


class RiskStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"


@dataclass(slots=True)
class TradeIntent:
    symbol: str
    direction: Direction
    entry: float
    stop: float
    target: float | None = None
    size: float | None = None
    setup: str = "generic"
    notes: str = ""


@dataclass(slots=True)
class Position:
    symbol: str
    direction: Direction
    size: float
    entry: float
    stop: float | None = None
    target: float | None = None
    broker_id: str | None = None
    mark_price: float | None = None


@dataclass(slots=True)
class Account:
    equity: float
    balance: float
    unrealized_pnl: float = 0.0
    realized_pnl_today: float = 0.0
    realized_pnl_week: float = 0.0
    consecutive_losses: int = 0
    trades_today: int = 0
    positions: list[Position] = field(default_factory=list)
    timestamp: datetime = field(default_factory=utc_now)


@dataclass(slots=True)
class MarketSnapshot:
    symbol: str
    price: float
    previous_close: float | None
    spread_pct: float | None
    context: dict[str, Any]
    execution: dict[str, Any]
    timestamp: datetime = field(default_factory=utc_now)
    source: str = "unknown"
    stale: bool = False


@dataclass(slots=True)
class Factor:
    name: str
    state: str
    evidence: str
    score: int
    required: bool = False

    @property
    def supportive(self) -> bool:
        return self.state == "supportive"


@dataclass(slots=True)
class ConfluenceResult:
    verdict: Verdict
    score: int
    max_score: int
    factors: list[Factor]
    summary: str


@dataclass(slots=True)
class RiskViolation:
    code: str
    severity: str
    message: str


@dataclass(slots=True)
class RiskResult:
    status: RiskStatus
    allowed: bool
    risk_amount: float
    risk_pct: float
    reward_risk: float | None
    position_size: float | None
    violations: list[RiskViolation] = field(default_factory=list)


@dataclass(slots=True)
class Alert:
    symbol: str
    severity: str
    alert_type: str
    message: str
    fingerprint: str
    timestamp: datetime = field(default_factory=utc_now)
