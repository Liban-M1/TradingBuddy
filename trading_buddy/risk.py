from __future__ import annotations

import math

from .models import Account, Direction, RiskResult, RiskStatus, RiskViolation, TradeIntent


class RiskEngine:
    """Deterministic risk checks. All amounts assume size × price units.

    Instrument-specific contract multipliers, FX conversion, fees and tick
    increments are intentionally not guessed; a production broker adapter must
    normalize these before this generic engine can be used for live decisions.
    """

    def __init__(self, settings):
        risk = settings.get("risk", default={})
        self.max_trade_risk_pct = float(risk.get("max_risk_per_trade_pct", 0.5))
        self.max_open_risk_pct = float(risk.get("max_total_open_risk_pct", 2.0))
        self.max_daily_loss_pct = float(risk.get("max_daily_loss_pct", 2.0))
        self.max_weekly_loss_pct = float(risk.get("max_weekly_loss_pct", 5.0))
        self.max_exposure_pct = float(risk.get("max_portfolio_exposure_pct", 100))
        self.min_reward_risk = float(risk.get("min_reward_risk", 1.5))
        self.max_spread_pct = float(risk.get("max_spread_pct", 0.2))
        self.max_trades_per_day = int(risk.get("max_trades_per_day", 5))
        self.max_consecutive_losses = int(risk.get("max_consecutive_losses", 3))

    def evaluate(self, intent: TradeIntent, account: Account, current_price: float,
                 spread_pct: float | None = None) -> RiskResult:
        violations: list[RiskViolation] = []
        def add(code: str, severity: str, message: str) -> None:
            violations.append(RiskViolation(code, severity, message))

        values = [intent.entry, intent.stop, current_price, account.equity]
        if intent.target is not None:
            values.append(intent.target)
        if intent.size is not None:
            values.append(intent.size)
        finite_inputs = all(math.isfinite(float(value)) for value in values)
        if not finite_inputs:
            add("NON_FINITE_INPUT", "critical", "Trade prices, size and equity must be finite numbers.")
        account_values = [account.equity, account.balance, account.unrealized_pnl,
                          account.realized_pnl_today, account.realized_pnl_week]
        position_values = [value for position in account.positions
                           for value in (position.size, position.entry, position.stop, position.mark_price)
                           if value is not None]
        if not all(math.isfinite(float(value)) for value in account_values + position_values):
            add("INVALID_ACCOUNT_STATE", "critical", "Account or position state contains non-finite values.")
        if any(position.size <= 0 or position.entry <= 0 or
               (position.stop is not None and position.stop <= 0) or
               (position.mark_price is not None and position.mark_price <= 0)
               for position in account.positions):
            add("INVALID_POSITION_STATE", "critical", "Open position size and prices must be positive.")
        if any(position.stop is None for position in account.positions):
            add("UNKNOWN_OPEN_RISK", "critical", "At least one open position has no stop; total open risk cannot be verified.")
        if any(position.stop is not None and
               ((position.direction == Direction.LONG and position.stop >= position.entry) or
                (position.direction == Direction.SHORT and position.stop <= position.entry))
               for position in account.positions):
            add("INVALID_OPEN_POSITION_STOP", "critical", "At least one open position has a stop on the invalid side of its entry.")
        if account.equity <= 0:
            add("INVALID_EQUITY", "critical", "Account equity must be greater than zero.")
        if account.trades_today < 0 or account.consecutive_losses < 0:
            add("INVALID_ACCOUNT_COUNTER", "critical", "Trade and loss-streak counters cannot be negative.")
        if not isinstance(intent.direction, Direction):
            add("INVALID_DIRECTION", "critical", "Direction must be long or short.")
        if intent.entry <= 0 or intent.stop <= 0 or current_price <= 0:
            add("INVALID_PRICE", "critical", "Entry, stop and current market price must be greater than zero.")
        if intent.size is not None and intent.size <= 0:
            add("INVALID_SIZE", "critical", "Explicit position size must be greater than zero.")

        if intent.direction == Direction.LONG and intent.stop >= intent.entry:
            add("INVALID_LONG_STOP", "critical", "A long stop must be below the entry.")
        elif intent.direction == Direction.SHORT and intent.stop <= intent.entry:
            add("INVALID_SHORT_STOP", "critical", "A short stop must be above the entry.")

        stop_distance = abs(intent.entry - intent.stop)
        if stop_distance <= 0:
            add("INVALID_STOP_DISTANCE", "critical", "Stop distance must be greater than zero.")

        reward_risk = None
        if intent.target is not None and stop_distance > 0:
            reward = intent.target - intent.entry if intent.direction == Direction.LONG else intent.entry - intent.target
            reward_risk = reward / stop_distance
            if reward <= 0:
                add("INVALID_TARGET", "critical", "Target is on the wrong side of entry.")
            elif reward_risk < self.min_reward_risk:
                add("MIN_REWARD_RISK", "critical", f"Reward/risk is {reward_risk:.2f}; minimum is {self.min_reward_risk:.2f}.")

        safe_equity = account.equity if math.isfinite(account.equity) and account.equity > 0 else 0.0
        valid_distance = math.isfinite(stop_distance) and stop_distance > 0
        allowed_risk_amount = safe_equity * self.max_trade_risk_pct / 100
        calculated_size = allowed_risk_amount / stop_distance if valid_distance and safe_equity > 0 else None
        if intent.size is not None:
            position_size = float(intent.size) if math.isfinite(float(intent.size)) and intent.size > 0 else None
        else:
            position_size = calculated_size
        risk_amount = (position_size * stop_distance) if position_size is not None and valid_distance else 0.0
        risk_pct = risk_amount / safe_equity * 100 if safe_equity > 0 else 0.0

        if risk_pct > self.max_trade_risk_pct + 1e-12:
            add("MAX_TRADE_RISK", "critical", f"Trade risk is {risk_pct:.2f}%; maximum is {self.max_trade_risk_pct:.2f}%.")

        open_risk_amount = self.open_risk(account)
        open_risk_pct = open_risk_amount / safe_equity * 100 if safe_equity > 0 else math.inf
        proposed_open_risk_pct = open_risk_pct + risk_pct
        if proposed_open_risk_pct > self.max_open_risk_pct + 1e-12:
            add("MAX_OPEN_RISK", "critical", f"Proposed total open risk is {proposed_open_risk_pct:.2f}%; maximum is {self.max_open_risk_pct:.2f}%.")

        if account.realized_pnl_today <= -safe_equity * self.max_daily_loss_pct / 100:
            add("MAX_DAILY_LOSS", "critical", f"Daily realized loss reached the {self.max_daily_loss_pct:.2f}% limit.")
        if account.realized_pnl_week <= -safe_equity * self.max_weekly_loss_pct / 100:
            add("MAX_WEEKLY_LOSS", "critical", f"Weekly realized loss reached the {self.max_weekly_loss_pct:.2f}% limit.")
        if account.trades_today >= self.max_trades_per_day:
            add("MAX_TRADES_PER_DAY", "critical", f"{account.trades_today} trades taken today; maximum is {self.max_trades_per_day}.")
        if account.consecutive_losses >= self.max_consecutive_losses:
            add("LOSS_STREAK_LOCKOUT", "critical", f"{account.consecutive_losses} consecutive losses; lockout threshold is {self.max_consecutive_losses}.")

        if spread_pct is not None:
            if not math.isfinite(spread_pct) or spread_pct < 0:
                add("INVALID_SPREAD", "critical", "Spread percentage must be a finite, non-negative value.")
            elif spread_pct > self.max_spread_pct:
                add("MAX_SPREAD", "critical", f"Spread is {spread_pct:.3f}%; maximum is {self.max_spread_pct:.3f}%.")

        proposed_notional = self.current_notional(account) + ((position_size or 0) * current_price)
        exposure_pct = proposed_notional / safe_equity * 100 if safe_equity > 0 else math.inf
        if exposure_pct > self.max_exposure_pct:
            add("MAX_EXPOSURE", "critical", f"Proposed exposure is {exposure_pct:.2f}%; maximum is {self.max_exposure_pct:.2f}%.")

        allowed = not any(item.severity == "critical" for item in violations)
        return RiskResult(
            status=RiskStatus.PASS if allowed else RiskStatus.FAIL,
            allowed=allowed,
            risk_amount=risk_amount,
            risk_pct=risk_pct,
            reward_risk=reward_risk,
            position_size=position_size,
            violations=violations,
        )

    @staticmethod
    def open_risk(account: Account) -> float:
        total = 0.0
        for position in account.positions:
            if position.stop is not None:
                total += abs(position.size) * abs(position.entry - position.stop)
        return total

    @staticmethod
    def current_notional(account: Account) -> float:
        # Entry is the fallback when a broker has not supplied a current mark.
        return sum(abs(position.size) * (position.mark_price or position.entry) for position in account.positions)
