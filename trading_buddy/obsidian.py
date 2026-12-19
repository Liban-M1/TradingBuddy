from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .models import Account, ConfluenceResult, MarketSnapshot, RiskResult, TradeIntent


class ObsidianWriter:
    def __init__(self, settings):
        vault = settings.get("obsidian", "vault_path")
        self.vault = Path(vault).expanduser().resolve() if vault else None
        self.root = self.vault / settings.get("obsidian", "root_folder", default="TradingBuddy") if self.vault else None
        if self.root:
            for folder in ("00 Dashboard", "01 Setups/Active", "01 Setups/Archived", "02 Trades/Active", "02 Trades/Closed", "03 Alerts", "04 Journal"):
                (self.root / folder).mkdir(parents=True, exist_ok=True)

    def _ensure_vault(self) -> Path:
        if self.root is None:
            raise ValueError("OBSIDIAN_VAULT is not configured. Set it in .env or the environment before writing notes.")
        return self.root

    def write_analysis(self, intent: TradeIntent, snapshot: MarketSnapshot, risk: RiskResult,
                       confluence: ConfluenceResult, account: Account) -> Path:
        self._ensure_vault()
        now = datetime.now(timezone.utc)
        setup_id = self._setup_id(intent, now)
        is_active = risk.allowed and confluence.verdict.value != "reject"
        path = self.root / "01 Setups" / ("Active" if is_active else "Archived") / f"{setup_id}.md"
        factor_rows = "\n".join("| {} | {} | {} | {} |".format(f.name, f.state, f.evidence.replace("|", "/"), f.score) for f in confluence.factors)
        violation_rows = "\n".join(f"- **{v.code}** ({v.severity}): {v.message}" for v in risk.violations) or "- None"
        frontmatter = {
            "type": "setup", "setup_id": setup_id, "symbol": intent.symbol,
            "direction": intent.direction.value, "status": "active" if is_active else "rejected",
            "created": now.isoformat(), "entry": intent.entry, "stop": intent.stop,
            "target": intent.target, "risk_pct": round(risk.risk_pct, 4),
            "reward_risk": risk.reward_risk, "risk_status": risk.status.value,
            "confluence_status": confluence.verdict.value, "confluence_score": confluence.score,
        }
        audit = {
            "risk": asdict(risk),
            "confluence": {"verdict": confluence.verdict.value, "score": confluence.score,
                           "max_score": confluence.max_score, "factors": [asdict(f) for f in confluence.factors]},
            "snapshot": asdict(snapshot),
        }
        note = f"""---
{json.dumps(frontmatter, indent=2)}
---

# {intent.symbol} {intent.direction.value.title()} Setup

**Setup ID:** `{setup_id}`  
**Created:** {now.isoformat()}  
**Setup:** {intent.setup}

## Thesis

{intent.notes or "No thesis supplied."}

## Market snapshot

- Source: {snapshot.source}
- Current price: `{snapshot.price}`
- Data timestamp: `{snapshot.timestamp.isoformat()}`
- Stale: `{snapshot.stale}`
- Spread: `{snapshot.spread_pct if snapshot.spread_pct is not None else "unavailable"}`

## Risk decision

- Status: **{risk.status.value.upper()}**
- Allowed: **{str(risk.allowed).upper()}**
- Suggested size: `{risk.position_size}`
- Risk amount: `{risk.risk_amount:.4f}`
- Risk: `{risk.risk_pct:.4f}%`
- Reward/risk: `{risk.reward_risk}`

{violation_rows}

## Confluence

- Verdict: **{confluence.verdict.value.upper()}**
- Score: `{confluence.score}/{confluence.max_score}`
- {confluence.summary}

| Factor | State | Evidence | Score |
|---|---|---|---:|
{factor_rows}

## Invalidation and decision

- Stop/invalidation reference: `{intent.stop}`
- Trader decision: Pending; this note is not an order.
- No order was submitted.

## Audit data

```json
{json.dumps(audit, indent=2, default=str)}
```
"""
        self._atomic_write(path, note)
        self._update_dashboard(account)
        return path

    def write_alert(self, symbol: str, severity: str, alert_type: str, message: str) -> Path:
        self._ensure_vault()
        now = datetime.now(timezone.utc)
        alert_id = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{symbol}-{alert_type}-{now:%Y%m%d%H%M%S-%f}")
        path = self.root / "03 Alerts" / f"{alert_id}.md"
        content = f"""---
type: alert
alert_id: {alert_id}
symbol: {symbol}
severity: {severity}
alert_type: {alert_type}
created: {now.isoformat()}
---

# {severity.upper()}: {symbol}

{message}
"""
        self._atomic_write(path, content)
        return path

    def write_daily_summary(self, account: Account) -> Path:
        self._ensure_vault()
        now = datetime.now(timezone.utc)
        date = now.strftime("%Y-%m-%d")
        path = self.root / "04 Journal" / f"{date}.md"
        content = f"""---
type: daily-summary
date: {date}
updated: {now.isoformat()}
---

# Trading Summary — {date}

- Equity: `{account.equity:.2f}`
- Balance: `{account.balance:.2f}`
- Unrealized P/L: `{account.unrealized_pnl:.2f}`
- Realized P/L today: `{account.realized_pnl_today:.2f}`
- Realized P/L this week: `{account.realized_pnl_week:.2f}`
- Trades today: `{account.trades_today}`
- Consecutive losses: `{account.consecutive_losses}`
- Open positions: `{len(account.positions)}`
"""
        self._atomic_write(path, content)
        self._update_dashboard(account)
        return path

    def _update_dashboard(self, account: Account) -> Path:
        self._ensure_vault()
        path = self.root / "00 Dashboard" / "Trading Dashboard.md"
        rows = "\n".join(f"| {p.symbol} | {p.direction.value} | {p.size} | {p.entry} | {p.stop or ''} | {p.target or ''} |" for p in account.positions) or "| None | | | | | |"
        content = f"""---
type: dashboard
updated: {datetime.now(timezone.utc).isoformat()}
---

# Trading Dashboard

> Read-only status view. Values reflect the manual/broker-state adapter and may be stale.

## Account
- Equity: `{account.equity:.2f}`
- Balance: `{account.balance:.2f}`
- Unrealized P/L: `{account.unrealized_pnl:.2f}`
- Realized P/L today: `{account.realized_pnl_today:.2f}`
- Realized P/L this week: `{account.realized_pnl_week:.2f}`

## Open positions
| Symbol | Direction | Size | Entry | Stop | Target |
|---|---|---:|---:|---:|---:|
{rows}

## Navigation
- [[Open Trades]]
- [[Risk Status]]
- [[Alerts Inbox]]
- [[Today]]
"""
        self._atomic_write(path, content)
        return path

    @staticmethod
    def _atomic_write(path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent, text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    @staticmethod
    def _setup_id(intent: TradeIntent, now: datetime) -> str:
        symbol = re.sub(r"[^A-Za-z0-9]+", "", intent.symbol).upper()
        return f"{symbol}-{now:%Y%m%d-%H%M%S-%f}"
