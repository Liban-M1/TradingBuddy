from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def _expand(value: Any) -> Any:
    if isinstance(value, str):
        expanded = os.path.expanduser(value)
        return _ENV_PATTERN.sub(lambda m: os.environ.get(m.group(1), m.group(2) or ""), expanded)
    if isinstance(value, dict):
        return {key: _expand(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand(item) for item in value]
    return value


class Settings:
    def __init__(self, path: str | Path = "config.yaml", *, load_env: bool = True):
        self.path = Path(path)
        if load_env:
            load_dotenv()
        if not self.path.is_file():
            raise FileNotFoundError(f"Configuration not found: {self.path}")
        raw = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError("Configuration root must be a YAML mapping")
        self.data: dict[str, Any] = _expand(raw)
        self.validate()

    def get(self, *keys: str, default: Any = None) -> Any:
        current: Any = self.data
        for key in keys:
            if not isinstance(current, dict) or key not in current:
                return default
            current = current[key]
        return current

    def require(self, *keys: str) -> Any:
        marker = object()
        value = self.get(*keys, default=marker)
        if value is marker:
            raise KeyError(".".join(keys))
        return value

    def validate(self) -> None:
        equity = self.get("account", "equity", default=None)
        if equity is None or not math.isfinite(float(equity)) or float(equity) <= 0:
            raise ValueError("account.equity must be a finite value greater than zero")
        risk = self.get("risk", default={}) or {}
        if not isinstance(risk, dict):
            raise ValueError("risk must be a YAML mapping")
        defaults = {"max_risk_per_trade_pct": 0.5, "max_total_open_risk_pct": 2.0,
                    "max_daily_loss_pct": 2.0, "max_weekly_loss_pct": 5.0,
                    "max_portfolio_exposure_pct": 100.0, "min_reward_risk": 1.5,
                    "max_spread_pct": 0.2}
        for key, fallback in defaults.items():
            value = float(risk.get(key, fallback))
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"risk.{key} must be a finite value greater than zero")
        for key, fallback in (("max_trades_per_day", 5), ("max_consecutive_losses", 3)):
            if int(risk.get(key, fallback)) < 1:
                raise ValueError(f"risk.{key} must be at least 1")
        if int(self.get("market", "rsi_period", default=14)) < 2:
            raise ValueError("market.rsi_period must be at least 2")
        min_score = int(self.get("confluence", "min_score", default=3))
        if not 1 <= min_score <= 5:
            raise ValueError("confluence.min_score must be between 1 and 5")
