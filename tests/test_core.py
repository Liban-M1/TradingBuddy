from types import SimpleNamespace

import pytest

from trading_buddy.models import Account, Direction, Position, TradeIntent
from trading_buddy.risk import RiskEngine


def make_settings(overrides=None):
    risk = {
        "max_risk_per_trade_pct": 0.5,
        "max_total_open_risk_pct": 2.0,
        "max_daily_loss_pct": 2.0,
        "max_weekly_loss_pct": 5.0,
        "max_portfolio_exposure_pct": 500,
        "min_reward_risk": 1.5,
        "max_spread_pct": 0.2,
        "max_trades_per_day": 5,
        "max_consecutive_losses": 3,
    }
    risk.update(overrides or {})
    return SimpleNamespace(get=lambda *keys, default=None: risk if keys == ("risk",) else default)


def test_position_size_is_risk_first_and_reward_risk_correct():
    engine = RiskEngine(make_settings())
    result = engine.evaluate(
        TradeIntent("EURUSD=X", Direction.LONG, 1.085, 1.083, 1.088),
        Account(equity=10_000, balance=10_000),
        1.085,
    )
    assert result.allowed
    assert result.risk_pct == 0.5
    assert result.risk_amount == 50
    assert result.position_size == pytest.approx(25_000)
    assert result.reward_risk == pytest.approx(1.5)


def test_explicit_oversized_position_is_rejected():
    result = RiskEngine(make_settings()).evaluate(
        TradeIntent("AAPL", Direction.LONG, 100, 98, 104, size=30),
        Account(10_000, 10_000), 100,
    )
    assert not result.allowed
    assert any(v.code == "MAX_TRADE_RISK" for v in result.violations)


def test_invalid_long_stop_is_rejected():
    result = RiskEngine(make_settings()).evaluate(
        TradeIntent("AAPL", Direction.LONG, 100, 101), Account(10_000, 10_000), 100
    )
    assert not result.allowed
    assert any(v.code == "INVALID_LONG_STOP" for v in result.violations)


def test_daily_loss_and_trade_count_are_hard_lockouts():
    engine = RiskEngine(make_settings())
    intent = TradeIntent("AAPL", Direction.LONG, 100, 98, 104)
    for account, expected in [
        (Account(10_000, 9_800, realized_pnl_today=-200), "MAX_DAILY_LOSS"),
        (Account(10_000, 10_000, trades_today=5), "MAX_TRADES_PER_DAY"),
        (Account(10_000, 10_000, consecutive_losses=3), "LOSS_STREAK_LOCKOUT"),
    ]:
        result = engine.evaluate(intent, account, 100)
        assert not result.allowed
        assert any(v.code == expected for v in result.violations)


def test_minimum_reward_risk_and_spread_are_hard_limits():
    engine = RiskEngine(make_settings())
    intent = TradeIntent("AAPL", Direction.LONG, 100, 98, 102)
    account = Account(10_000, 10_000)
    low_rr = engine.evaluate(intent, account, 100)
    assert not low_rr.allowed
    assert any(v.code == "MIN_REWARD_RISK" and v.severity == "critical" for v in low_rr.violations)
    wide_spread = engine.evaluate(TradeIntent("AAPL", Direction.LONG, 100, 98, 104), account, 100, spread_pct=0.21)
    assert not wide_spread.allowed
    assert any(v.code == "MAX_SPREAD" for v in wide_spread.violations)


def test_open_risk_uses_known_stops_and_position_sizes():
    engine = RiskEngine(make_settings())
    account = Account(10_000, 10_000, positions=[
        Position("EURUSD=X", Direction.LONG, 5_000, 1.085, 1.083)
    ])
    assert engine.open_risk(account) == pytest.approx(10)


def test_missing_stop_on_existing_position_fails_closed():
    engine = RiskEngine(make_settings())
    account = Account(10_000, 10_000, positions=[
        Position("AAPL", Direction.LONG, 10, 100, stop=None)
    ])
    result = engine.evaluate(TradeIntent("MSFT", Direction.LONG, 100, 98), account, 100)
    assert not result.allowed
    assert any(v.code == "UNKNOWN_OPEN_RISK" for v in result.violations)


def test_exposure_limit_uses_mark_price_and_fails_closed():
    engine = RiskEngine(make_settings({"max_portfolio_exposure_pct": 10}))
    account = Account(10_000, 10_000, positions=[
        Position("AAPL", Direction.LONG, 10, 100, 95, mark_price=110)
    ])
    result = engine.evaluate(TradeIntent("AAPL", Direction.LONG, 100, 98), account, 100)
    assert not result.allowed
    assert any(v.code == "MAX_EXPOSURE" for v in result.violations)
