import json
from types import SimpleNamespace

from trading_buddy.broker import ManualBroker
from trading_buddy.models import Direction
from trading_buddy.settings import Settings


def test_manual_broker_loads_read_only_position_state(tmp_path):
    state = tmp_path / "broker.json"
    state.write_text(json.dumps({"equity": 12000, "positions": [{"symbol": "aapl", "direction": "long", "size": 2, "entry": 100, "stop": 95, "mark_price": 102}]}))
    settings = SimpleNamespace(get=lambda *keys, default=None: 10_000 if keys == ("account", "equity") else default)
    account = ManualBroker(settings, state).get_account()
    assert account.equity == 12000
    assert account.positions[0].symbol == "AAPL"
    assert account.positions[0].direction == Direction.LONG
    assert account.positions[0].mark_price == 102


def test_settings_expands_environment_placeholders(tmp_path, monkeypatch):
    monkeypatch.setenv("OBSIDIAN_VAULT", str(tmp_path / "vault"))
    config = tmp_path / "config.yaml"
    config.write_text("account:\n  equity: 10000\nrisk:\n  max_risk_per_trade_pct: 0.5\n  max_total_open_risk_pct: 2\n  max_daily_loss_pct: 2\n  max_weekly_loss_pct: 5\nobsidian:\n  vault_path: ${OBSIDIAN_VAULT}\n")
    settings = Settings(config, load_env=False)
    assert settings.get("obsidian", "vault_path") == str(tmp_path / "vault")
