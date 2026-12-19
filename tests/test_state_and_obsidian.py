import json
from types import SimpleNamespace

import pytest

from trading_buddy.models import Account, ConfluenceResult, Direction, Factor, MarketSnapshot, RiskResult, RiskStatus, TradeIntent, Verdict
from trading_buddy.obsidian import ObsidianWriter
from trading_buddy.setup_store import SetupStore


def test_setup_store_upsert_is_stable_and_writes_valid_json(tmp_path):
    store = SetupStore(tmp_path / "state.json")
    store.upsert({"setup_id": "id-1", "status": "active"})
    store.upsert({"setup_id": "id-1", "status": "invalidated"})
    assert store.list() == [{"setup_id": "id-1", "status": "invalidated"}]
    assert json.loads((tmp_path / "state.json").read_text())[0]["status"] == "invalidated"


def test_obsidian_analysis_creates_note_and_dashboard(tmp_path):
    settings = SimpleNamespace(get=lambda *keys, default=None: {
        ("obsidian", "vault_path"): str(tmp_path / "vault"),
        ("obsidian", "root_folder"): "TradingBuddy",
    }.get(keys, default))
    writer = ObsidianWriter(settings)
    intent = TradeIntent("ABC", Direction.LONG, 10, 9, 12)
    snapshot = MarketSnapshot("ABC", 10, 9, None, {"last_bar": {"timestamp": "now"}}, {"last_bar": {"timestamp": "now"}}, source="fixture")
    risk = RiskResult(RiskStatus.PASS, True, 50, 0.5, 2.0, 50, [])
    confluence = ConfluenceResult(Verdict.PASS, 4, 5, [Factor("trend", "supportive", "EMA evidence", 1)], "score")
    path = writer.write_analysis(intent, snapshot, risk, confluence, Account(10_000, 10_000))
    assert path.exists()
    assert "No order was submitted" in path.read_text()
    assert (tmp_path / "vault/TradingBuddy/00 Dashboard/Trading Dashboard.md").exists()


def test_obsidian_requires_vault_only_when_writing():
    writer = ObsidianWriter(SimpleNamespace(get=lambda *keys, default=None: default))
    with pytest.raises(ValueError, match="OBSIDIAN_VAULT"):
        writer.write_daily_summary(Account(100, 100))
