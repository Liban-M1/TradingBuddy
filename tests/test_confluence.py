from types import SimpleNamespace

from trading_buddy.confluence import ConfluenceEngine
from trading_buddy.models import Direction, MarketSnapshot, TradeIntent, Verdict


def engine():
    return ConfluenceEngine(SimpleNamespace(get=lambda *keys, default=None: {
        "min_score": 3,
        "required_factors": ["trend", "structure", "location", "execution"],
    } if keys == ("confluence",) else default))


def test_missing_required_data_rejects_instead_of_fabricating():
    snapshot = MarketSnapshot("ABC", 10, None, None, {}, {})
    result = engine().evaluate(TradeIntent("ABC", Direction.LONG, 10, 9), snapshot)
    assert result.verdict == Verdict.REJECT
    assert any(f.state == "unknown" for f in result.factors)
    assert result.max_score == len(result.factors)


def test_confluence_returns_explainable_factors():
    snapshot = MarketSnapshot(
        "ABC", 100, 99, None,
        {"ema_fast": 101, "ema_slow": 100, "previous_close": 99,
         "last_bar": {"close": 101}},
        {"rsi": 60, "last_bar": {"close": 100}},
    )
    result = engine().evaluate(TradeIntent("ABC", Direction.LONG, 100, 98), snapshot)
    assert result.verdict == Verdict.PASS
    assert all(f.evidence for f in result.factors)
    assert {f.name for f in result.factors} == {"trend", "structure", "location", "momentum", "execution"}
