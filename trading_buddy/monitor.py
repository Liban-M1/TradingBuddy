from __future__ import annotations

import json
from pathlib import Path

from .models import Direction


class SetupMonitor:
    """Polling read-only monitor for registered setups and manual positions."""
    def __init__(self, settings, market_data, broker, obsidian, setup_store=None,
                 alert_state_path: str | Path = "monitor_alerts.json"):
        from .setup_store import SetupStore
        self.settings = settings
        self.market_data = market_data
        self.broker = broker
        self.obsidian = obsidian
        self.setup_store = setup_store or SetupStore()
        self.interval = max(1, int(settings.get("broker", "polling_seconds", default=30)))
        self.alert_state_path = Path(alert_state_path)
        self._sent = self._load_sent()

    def run_once(self) -> list[Path]:
        paths: list[Path] = []
        account = self.broker.get_account()
        equity = account.equity
        if equity > 0:
            daily_limit = float(self.settings.get("risk", "max_daily_loss_pct", default=2.0))
            weekly_limit = float(self.settings.get("risk", "max_weekly_loss_pct", default=5.0))
            if account.realized_pnl_today <= -equity * daily_limit / 100:
                path = self._alert("ACCOUNT", "MAX_DAILY_LOSS", "critical", f"Realized daily loss has reached the {daily_limit:.2f}% policy limit.", fingerprint=f"ACCOUNT:MAX_DAILY_LOSS:{account.timestamp:%Y-%m-%d}")
                if path: paths.append(path)
            else:
                self._resolve(f"ACCOUNT:MAX_DAILY_LOSS:{account.timestamp:%Y-%m-%d}")
            if account.realized_pnl_week <= -equity * weekly_limit / 100:
                path = self._alert("ACCOUNT", "MAX_WEEKLY_LOSS", "critical", f"Realized weekly loss has reached the {weekly_limit:.2f}% policy limit.", fingerprint=f"ACCOUNT:MAX_WEEKLY_LOSS:{account.timestamp:%G-W%V}")
                if path: paths.append(path)
            else:
                self._resolve(f"ACCOUNT:MAX_WEEKLY_LOSS:{account.timestamp:%G-W%V}")

        setups = self.setup_store.list()
        for setup in setups:
            if setup.get("status") != "active":
                continue
            try:
                snapshot = self.market_data.snapshot(setup["symbol"])
            except Exception as exc:
                path = self._alert(setup["setup_id"], "DATA_ERROR", "high", f"Market snapshot unavailable; monitoring is degraded. {exc}")
                if path: paths.append(path)
                continue
            if snapshot.stale:
                path = self._alert(setup["setup_id"], "STALE_DATA", "high", f"Market data for {setup['symbol']} is stale; no current assessment is available.")
                if path: paths.append(path)
                continue
            self._resolve(f"{setup['setup_id']}:STALE_DATA")
            self._resolve(f"{setup['setup_id']}:DATA_ERROR")
            price = snapshot.price
            direction = Direction(setup["direction"])
            stop = float(setup["stop"])
            target = float(setup["target"]) if setup.get("target") is not None else None
            invalidated = (direction == Direction.LONG and price <= stop) or (direction == Direction.SHORT and price >= stop)
            target_hit = target is not None and ((direction == Direction.LONG and price >= target) or (direction == Direction.SHORT and price <= target))
            if invalidated:
                setup["status"] = "invalidated"
                path = self._alert(setup["setup_id"], "INVALIDATION", "high", f"Setup invalidated: {setup['symbol']} price {price} crossed stop/invalidation {stop}. No order was placed.")
                if path: paths.append(path)
            elif target_hit:
                setup["status"] = "target_reached"
                path = self._alert(setup["setup_id"], "TARGET_REACHED", "medium", f"Reference target {target} reached at market price {price} for {setup['symbol']}. No order was placed.")
                if path: paths.append(path)
        self.setup_store.update_all(setups)

        for position in account.positions:
            if position.stop is None and position.target is None:
                continue
            try:
                snapshot = self.market_data.snapshot(position.symbol)
            except Exception as exc:
                path = self._alert(position.broker_id or position.symbol, "POSITION_DATA_ERROR", "high", f"Cannot monitor open position {position.symbol}; market data unavailable: {exc}")
                if path: paths.append(path)
                continue
            subject = position.broker_id or position.symbol
            if snapshot.stale:
                path = self._alert(subject, "POSITION_STALE_DATA", "high", f"Cannot reliably monitor position {position.symbol}: market snapshot is stale.")
                if path: paths.append(path)
                continue
            self._resolve(f"{subject}:POSITION_STALE_DATA")
            self._resolve(f"{subject}:POSITION_DATA_ERROR")
            stop_hit = position.stop is not None and ((position.direction == Direction.LONG and snapshot.price <= position.stop) or (position.direction == Direction.SHORT and snapshot.price >= position.stop))
            target_hit = position.target is not None and ((position.direction == Direction.LONG and snapshot.price >= position.target) or (position.direction == Direction.SHORT and snapshot.price <= position.target))
            if stop_hit:
                path = self._alert(subject, "POSITION_STOP", "critical", f"Position stop level reached for {position.symbol}: price {snapshot.price}, stop {position.stop}. This alert does not close the position.")
                if path: paths.append(path)
            else:
                self._resolve(f"{subject}:POSITION_STOP")
            if target_hit:
                path = self._alert(subject, "POSITION_TARGET", "medium", f"Position target level reached for {position.symbol}: price {snapshot.price}, target {position.target}. This alert does not close the position.")
                if path: paths.append(path)
            else:
                self._resolve(f"{subject}:POSITION_TARGET")
        return paths

    def run_forever(self) -> None:
        import time
        while True:
            try:
                self.run_once()
            except Exception as exc:
                print(f"Monitor error: {exc}")
            time.sleep(self.interval)

    def _alert(self, subject: str, kind: str, severity: str, message: str,
               fingerprint: str | None = None) -> Path | None:
        fingerprint = fingerprint or f"{subject}:{kind}"
        if fingerprint in self._sent:
            return None
        path = self.obsidian.write_alert(subject, severity, kind, message)
        self._sent.add(fingerprint)
        self._save_sent()
        return path

    def _resolve(self, fingerprint: str) -> None:
        if fingerprint in self._sent:
            self._sent.remove(fingerprint)
            self._save_sent()

    def _load_sent(self) -> set[str]:
        if not self.alert_state_path.exists():
            return set()
        try:
            return set(json.loads(self.alert_state_path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, TypeError):
            return set()

    def _save_sent(self) -> None:
        self.alert_state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.alert_state_path.with_suffix(self.alert_state_path.suffix + ".tmp")
        temporary.write_text(json.dumps(sorted(self._sent), indent=2), encoding="utf-8")
        temporary.replace(self.alert_state_path)
