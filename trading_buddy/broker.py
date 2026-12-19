from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from .models import Account, Direction, Position


class BrokerAdapter(Protocol):
    """Read-only broker boundary. Implementations must not submit orders."""
    def get_account(self) -> Account: ...


class ManualBroker:
    """Read-only account adapter backed by a local JSON state file."""

    def __init__(self, settings, state_path: str | Path | None = None):
        self.settings = settings
        self.state_path = Path(state_path or settings.get("broker", "state_path", default="broker_state.json"))

    def get_account(self) -> Account:
        raw: dict = {}
        if self.state_path.exists():
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                raise ValueError(f"Invalid broker state file {self.state_path}: {exc}") from exc
        equity = float(raw.get("equity", self.settings.get("account", "equity", default=10_000)))
        if equity <= 0:
            raise ValueError("Broker account equity must be positive")
        positions = []
        for item in raw.get("positions", []):
            positions.append(Position(
                symbol=str(item["symbol"]).upper(),
                direction=Direction(item["direction"]),
                size=float(item["size"]),
                entry=float(item["entry"]),
                stop=float(item["stop"]) if item.get("stop") is not None else None,
                target=float(item["target"]) if item.get("target") is not None else None,
                broker_id=item.get("broker_id"),
                mark_price=float(item["mark_price"]) if item.get("mark_price") is not None else None,
            ))
        return Account(
            equity=equity,
            balance=float(raw.get("balance", equity)),
            unrealized_pnl=float(raw.get("unrealized_pnl", 0)),
            realized_pnl_today=float(raw.get("realized_pnl_today", 0)),
            realized_pnl_week=float(raw.get("realized_pnl_week", 0)),
            consecutive_losses=int(raw.get("consecutive_losses", 0)),
            trades_today=int(raw.get("trades_today", 0)),
            positions=positions,
        )
