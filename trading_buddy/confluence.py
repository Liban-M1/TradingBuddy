from __future__ import annotations

import math

from .models import ConfluenceResult, Direction, Factor, MarketSnapshot, TradeIntent, Verdict


class ConfluenceEngine:
    """Small, explicit starter rules; replace with a documented playbook."""
    def __init__(self, settings):
        config = settings.get("confluence", default={})
        self.min_score = int(config.get("min_score", 3))
        self.required_factors = set(config.get("required_factors", ["trend", "structure", "location", "execution"]))

    def evaluate(self, intent: TradeIntent, snapshot: MarketSnapshot) -> ConfluenceResult:
        context, execution = snapshot.context, snapshot.execution
        factors = [
            self._trend(intent.direction, context),
            self._structure(intent.direction, context),
            self._location(intent, snapshot),
            self._momentum(intent.direction, execution),
            self._execution(intent, snapshot),
        ]
        for factor in factors:
            factor.required = factor.name in self.required_factors
        score = sum(factor.score for factor in factors)
        required = [factor for factor in factors if factor.name in self.required_factors]
        required_failed = any(factor.state != "supportive" for factor in required)
        if required_failed:
            verdict = Verdict.REJECT
        elif score >= self.min_score:
            verdict = Verdict.PASS
        else:
            verdict = Verdict.CAUTION
        states = ", ".join(f"{item.name}={item.state}" for item in required) or "none configured"
        summary = f"Confluence score {score}/{len(factors)}. Required factors: {states}."
        return ConfluenceResult(verdict, score, len(factors), factors, summary)

    @staticmethod
    def _number(data: dict, key: str) -> float | None:
        value = data.get(key)
        if value is None:
            return None
        try:
            result = float(value)
            return result if math.isfinite(result) else None
        except (TypeError, ValueError):
            return None

    def _trend(self, direction: Direction, context: dict) -> Factor:
        fast, slow = self._number(context, "ema_fast"), self._number(context, "ema_slow")
        if fast is None or slow is None:
            return Factor("trend", "unknown", "EMA data is unavailable.", 0)
        supportive = fast > slow if direction == Direction.LONG else fast < slow
        relation = "above" if fast > slow else "below" if fast < slow else "equal to"
        return Factor("trend", "supportive" if supportive else "neutral", f"Fast EMA {fast:.6f} is {relation} slow EMA {slow:.6f}.", int(supportive))

    def _structure(self, direction: Direction, context: dict) -> Factor:
        previous = self._number(context, "previous_close")
        fast = self._number(context, "ema_fast")
        if previous is None or fast is None:
            return Factor("structure", "unknown", "Previous close or fast EMA is unavailable.", 0)
        supportive = fast > previous if direction == Direction.LONG else fast < previous
        return Factor("structure", "supportive" if supportive else "neutral", f"Fast EMA is {'above' if fast > previous else 'below or equal to'} the previous close.", int(supportive))

    def _location(self, intent: TradeIntent, snapshot: MarketSnapshot) -> Factor:
        bar = snapshot.context.get("last_bar", {})
        close = self._number(bar, "close")
        if close is None:
            return Factor("location", "unknown", "Context close is unavailable.", 0)
        supportive = close >= intent.entry if intent.direction == Direction.LONG else close <= intent.entry
        relation = "at or above" if intent.direction == Direction.LONG else "at or below"
        return Factor("location", "supportive" if supportive else "neutral", f"Context close {close:.6f} is {relation} entry {intent.entry:.6f}.", int(supportive))

    def _momentum(self, direction: Direction, execution: dict) -> Factor:
        rsi = self._number(execution, "rsi")
        if rsi is None:
            return Factor("momentum", "unknown", "RSI is unavailable.", 0)
        supportive = 50 <= rsi <= 70 if direction == Direction.LONG else 30 <= rsi <= 50
        expected = "50–70" if direction == Direction.LONG else "30–50"
        return Factor("momentum", "supportive" if supportive else "neutral", f"RSI is {rsi:.1f}; preferred range is {expected}.", int(supportive))

    def _execution(self, intent: TradeIntent, snapshot: MarketSnapshot) -> Factor:
        price = self._number(snapshot.execution.get("last_bar", {}), "close")
        if price is None or not math.isfinite(snapshot.price):
            return Factor("execution", "unknown", "Current execution price is unavailable.", 0)
        chase_limit = max(abs(intent.entry - intent.stop) * 0.5, snapshot.price * 0.001)
        distance = abs(snapshot.price - intent.entry)
        supportive = distance <= chase_limit
        state = "supportive" if supportive else "weak"
        return Factor("execution", state, f"Current price is {distance:.6f} from entry (maximum chase distance {chase_limit:.6f}).", int(supportive))
