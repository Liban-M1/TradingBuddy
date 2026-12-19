from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .broker import BrokerAdapter
from .confluence import ConfluenceEngine
from .market_data import YahooMarketData
from .models import Direction, RiskStatus, RiskViolation, TradeIntent
from .obsidian import ObsidianWriter
from .risk import RiskEngine
from .setup_store import SetupStore


class TradingBuddyTools:
    """Narrow read-only tools exposed to the CLI/agent layer."""
    def __init__(self, settings, market_data: YahooMarketData, broker: BrokerAdapter,
                 risk_engine: RiskEngine, confluence: ConfluenceEngine,
                 obsidian: ObsidianWriter, setup_store: SetupStore | None = None):
        self.settings = settings
        self.market_data = market_data
        self.broker = broker
        self.risk_engine = risk_engine
        self.confluence = confluence
        self.obsidian = obsidian
        self.setup_store = setup_store or SetupStore()

    def get_account(self) -> dict[str, Any]:
        return asdict(self.broker.get_account())

    def get_market_snapshot(self, symbol: str) -> dict[str, Any]:
        return asdict(self.market_data.snapshot(symbol))

    def analyze_trade(self, symbol: str, direction: str, entry: float, stop: float,
                      target: float | None = None, size: float | None = None,
                      setup: str = "generic", notes: str = "") -> dict[str, Any]:
        intent = TradeIntent(symbol=symbol.strip().upper(), direction=Direction(direction.lower()),
                             entry=float(entry), stop=float(stop),
                             target=float(target) if target is not None else None,
                             size=float(size) if size is not None else None,
                             setup=setup, notes=notes)
        account = self.broker.get_account()
        snapshot = self.market_data.snapshot(intent.symbol)
        risk = self.risk_engine.evaluate(intent, account, snapshot.price, snapshot.spread_pct)
        if snapshot.stale:
            risk.allowed = False
            risk.status = RiskStatus.FAIL
            risk.violations.append(RiskViolation("STALE_MARKET_DATA", "critical", "Market snapshot is stale; analysis cannot pass risk validation."))
        confluence = self.confluence.evaluate(intent, snapshot)
        note_path = self.obsidian.write_analysis(intent, snapshot, risk, confluence, account)
        setup_id = note_path.stem
        monitor = risk.allowed and confluence.verdict.value != "reject"
        self.setup_store.upsert({
            "setup_id": setup_id, "symbol": intent.symbol, "direction": intent.direction.value,
            "entry": intent.entry, "stop": intent.stop, "target": intent.target,
            "status": "active" if monitor else "rejected", "created": snapshot.timestamp.isoformat(),
            "risk_allowed": risk.allowed, "confluence": confluence.verdict.value,
        })
        return {
            "setup": asdict(intent), "risk": asdict(risk),
            "confluence": {"verdict": confluence.verdict.value, "score": confluence.score,
                           "max_score": confluence.max_score, "summary": confluence.summary,
                           "factors": [asdict(factor) for factor in confluence.factors]},
            "market": {"price": snapshot.price, "timestamp": snapshot.timestamp.isoformat(),
                       "source": snapshot.source, "stale": snapshot.stale,
                       "context_timestamp": snapshot.context.get("last_bar", {}).get("timestamp"),
                       "execution_timestamp": snapshot.execution.get("last_bar", {}).get("timestamp")},
            "obsidian_note": str(note_path), "monitoring": monitor, "order_submitted": False,
        }

    def write_daily_summary(self) -> dict[str, Any]:
        account = self.broker.get_account()
        return {"summary_path": str(self.obsidian.write_daily_summary(account))}

    @staticmethod
    def list_capabilities() -> dict[str, Any]:
        return {"tools": ["get_account", "get_market_snapshot", "analyze_trade", "write_daily_summary"],
                "read_only": True, "order_submission": False}
