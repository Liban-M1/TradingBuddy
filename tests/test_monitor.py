from datetime import datetime, timezone
from types import SimpleNamespace

from trading_buddy.models import Account, Direction, MarketSnapshot, Position
from trading_buddy.monitor import SetupMonitor
from trading_buddy.setup_store import SetupStore


class FakeMarket:
    def __init__(self, price, stale=False):
        self.price = price
        self.stale = stale

    def snapshot(self, symbol):
        return MarketSnapshot(symbol, self.price, None, None, {}, {}, stale=self.stale)


class FakeObsidian:
    def __init__(self):
        self.alerts = []

    def write_alert(self, symbol, severity, alert_type, message):
        self.alerts.append((symbol, alert_type, message))
        return f"{symbol}:{alert_type}"


class FakeBroker:
    def __init__(self, account):
        self.account = account

    def get_account(self):
        return self.account


def test_monitor_invalidates_and_deduplicates_setup_alert(tmp_path):
    store = SetupStore(tmp_path / "setups.json")
    store.upsert({"setup_id": "s1", "symbol": "ABC", "direction": "long", "stop": 9, "target": 12, "status": "active"})
    account = Account(10_000, 10_000)
    writer = FakeObsidian()
    monitor = SetupMonitor(
        SimpleNamespace(get=lambda *keys, default=None: default), FakeMarket(8),
        FakeBroker(account), writer, store, tmp_path / "alerts.json",
    )
    assert len(monitor.run_once()) == 1
    assert store.list()[0]["status"] == "invalidated"
    assert monitor.run_once() == []
    assert len(writer.alerts) == 1


def test_monitor_position_stop_alert_resets_after_condition_clears(tmp_path):
    account = Account(10_000, 10_000, positions=[
        Position("ABC", Direction.LONG, 1, 10, stop=9, broker_id="p1")
    ])
    store = SetupStore(tmp_path / "setups.json")
    writer = FakeObsidian()
    market = FakeMarket(8)
    monitor = SetupMonitor(SimpleNamespace(get=lambda *keys, default=None: default), market,
                           FakeBroker(account), writer, store, tmp_path / "alerts.json")
    assert len(monitor.run_once()) == 1
    assert monitor.run_once() == []
    market.price = 10
    assert monitor.run_once() == []
    market.price = 8
    assert len(monitor.run_once()) == 1
    assert len(writer.alerts) == 2
