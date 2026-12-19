# TradingBuddy

A local, read-only trading operations assistant: deterministic risk checks and transparent confluence rules behind a small CLI, with setup/alert notes written to Obsidian. It observes, explains, warns, and journals. **It does not place, modify, or close orders.** The trader remains responsible for every decision.

> **Prototype only.** Yahoo Finance data can be delayed, manual broker state can be incomplete, and sizing is generic (`size × price distance`). Do not use the output as broker-grade risk validation or for live execution. Contract multipliers, FX conversions, commissions, slippage, margin, price increments, and a broker quote feed are not implemented.

## What is in this repository

- Local CLI with `help`, account summary, Yahoo market snapshot, trade analysis, and daily journal commands.
- Manual, JSON-backed read-only broker adapter.
- Deterministic policy checks: stop/target direction, size, per-trade and aggregate open risk, daily/weekly loss, trade count, loss streak, spread, reward/risk, and notional exposure.
- Explainable confluence factors with explicit evidence and fail-closed behavior when required inputs are missing.
- Atomic local setup-state writes and a polling monitor for planned setups and manually recorded positions.
- Obsidian setup notes, alert notes, daily summaries, and dashboard.
- Unit tests for the policy engine, missing data, persistence, and note writing.

The “Hermes-style” interface is currently a deterministic local command router, **not an authenticated Hermes/LLM connection**. The tool boundary is modular for a later adapter. No order-action tools exist.

## Install

Python 3.11 or newer is required.

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set `OBSIDIAN_VAULT` to the absolute path of an existing vault. TradingBuddy creates a `TradingBuddy/` folder inside it. `help` and `account` work without a vault; commands that write notes require it.

Review `config.yaml` before use. The initial equity is a manual value (`account.equity`). Do not assume Yahoo quotes are live. `config.yaml` uses Yahoo's `5m` execution and `1h` context bars by default; Yahoo intraday history and symbol coverage are limited.

## Run

```bash
python -m trading_buddy.cli help
python -m trading_buddy.cli account
python -m trading_buddy.cli 'market AAPL'
python -m trading_buddy.cli 'analyze AAPL long entry 200 stop 198 target 205'
python -m trading_buddy.cli summary
```

Or start an interactive session:

```bash
python -m trading_buddy.cli
```

Commands:

```text
help
account
market EURUSD=X
analyze EURUSD=X long entry 1.0850 stop 1.0830 target 1.0910
analyze AAPL long entry 200 stop 198 target 205 size 10
summary
quit
```

Analysis fetches market data, evaluates deterministic risk and confluence, and writes a setup note. A failed hard risk check or rejected required confluence factor is not registered for monitoring. The result always says that no order was submitted. A successful risk result is **not** a trade recommendation.

## Manual read-only account state

The adapter reads `broker_state.json` if present; otherwise it uses `account.equity` in `config.yaml` and an empty position list. This file is ignored by Git. Example:

```json
{
  "equity": 10000,
  "balance": 10000,
  "unrealized_pnl": 0,
  "realized_pnl_today": 0,
  "realized_pnl_week": 0,
  "consecutive_losses": 0,
  "trades_today": 0,
  "positions": [
    {
      "symbol": "AAPL",
      "direction": "long",
      "size": 10,
      "entry": 200,
      "stop": 195,
      "target": 210,
      "mark_price": 202,
      "broker_id": "MANUAL-001"
    }
  ]
}
```

Keep this state accurate yourself. It is not reconciled with an actual broker.

## Monitor

After an analysis records an eligible setup, run one polling pass:

```bash
python -m trading_buddy.cli --monitor
```

Or keep polling while the process is running:

```bash
python -m trading_buddy.cli --watch
```

Polling interval is `broker.polling_seconds`. The monitor checks setup invalidation/target reference levels, stop/target levels on manually recorded positions, daily/weekly realized loss limits, and data availability. Alerts are written to Obsidian and deduplicated in local ignored state files. Yahoo's bars are not a dependable tick feed; polling more often than the data provider updates does not make monitoring real-time. Position alerts are notifications only and never close a position.

## Obsidian output

Generated under `<OBSIDIAN_VAULT>/TradingBuddy/`:

```text
00 Dashboard/Trading Dashboard.md
01 Setups/Active/
01 Setups/Archived/
02 Trades/Active/
02 Trades/Closed/
03 Alerts/
04 Journal/
```

The setup and monitor state files (`active_setups.json`, `monitor_alerts.json`) are canonical local state for this MVP; notes are human-facing output and not used to infer broker truth.

## Risk/confluence behavior

`config.yaml` contains the starter policy. Critical risk violations block a risk pass. Reward/risk below the configured minimum, spread above the maximum, hard loss limits, over-sized intents, invalid stops, and maximum exposure all block. Missing required confluence evidence yields `REJECT`, rather than invented values. The starter factor rules (EMA alignment, simple structure comparison, entry location, RSI band, and chase distance) are generic placeholders and should be replaced with your written playbook before relying on them.

Position sizing is currently:

```text
allowed_risk = equity × max_risk_per_trade_pct / 100
size = allowed_risk / abs(entry − stop)
```

That arithmetic is not universally valid across asset classes. The exposure and risk checks are also approximate without contract metadata and account-currency conversions. Treat these as prototype demonstrations only.

## Tests

```bash
pytest -q
```

## Build plan / status

| Phase | Goal | Current state |
|---|---|---|
| 0 — Define the rules | Document markets, broker, setups, risk and alerts | Starter policy in `config.yaml`; actual user playbook and broker not specified |
| 1 — Read-only foundation | Account/position abstraction, market snapshot, notes | Manual JSON account and Yahoo adapter; no broker sync |
| 2 — Setup monitoring | Confluence, setup tracking, invalidations, alerts | Generic rules and polling monitor implemented; data feed is not real-time |
| 3 — Risk guardrails | Deterministic limits and tests | Core generic controls implemented; instrument specifications/news/correlation/session rules remain |
| 4 — Human-approved execution | Stage and explicitly approve orders | Out of scope; no order API or action tool is present |
| 5 — Analytics | Replay, performance and post-trade review | Not implemented |

## Next decisions needed for production-grade matching

Before expanding this into the broader Trading Buddy brief, specify the broker/platform, traded asset classes, chart/data provider, account base currency, actual contract specifications, timeframes, written setup playbook, required confluence factors, and operational alert channels. Then add read-only broker synchronization and normalize contract risk before considering any order staging. Keep execution disabled until reconciliation, failure recovery, tests, audit logging, and independent safety controls are in place.
