from __future__ import annotations

import re
from dataclasses import dataclass

from .tools import TradingBuddyTools


SYSTEM_PROMPT = """You are a trading safety and analysis assistant.
You observe, warn, explain, and journal; the user remains the trader.
Never claim certainty, fabricate missing data, or submit, modify, or close orders.
Deterministic risk checks are authoritative. State missing/stale data explicitly.
""".strip()


@dataclass(slots=True)
class AgentResponse:
    text: str
    tool_calls: list[dict]


class HermesAgent:
    """Local deterministic Hermes-style command router; no LLM is connected."""
    ANALYZE = re.compile(
        r"\banalyze\s+(?P<symbol>[A-Za-z0-9._=/^=-]+)\s+(?P<direction>long|short)\s+"
        r"entry\s*(?P<entry>[+-]?[0-9]*\.?[0-9]+)\s+stop\s*(?P<stop>[+-]?[0-9]*\.?[0-9]+)"
        r"(?:\s+target\s*(?P<target>[+-]?[0-9]*\.?[0-9]+))?"
        r"(?:\s+size\s*(?P<size>[+-]?[0-9]*\.?[0-9]+))?", re.IGNORECASE)

    def __init__(self, tools: TradingBuddyTools):
        self.tools = tools
        self.system_prompt = SYSTEM_PROMPT

    def run(self, message: str) -> AgentResponse:
        lowered = message.strip().lower()
        if lowered in {"help", "/help"}:
            return AgentResponse(self._help(), [])
        if lowered in {"account", "status", "portfolio"}:
            account = self.tools.get_account()
            return AgentResponse(self._render_account(account), [{"tool": "get_account", "arguments": {}, "result": account}])
        if lowered.startswith("market ") or lowered.startswith("quote "):
            symbol = message.split(maxsplit=1)[1].strip()
            snapshot = self.tools.get_market_snapshot(symbol)
            price = snapshot["price"]
            return AgentResponse(f"{snapshot['symbol']} latest price: `{price}` ({snapshot['source']}, {snapshot['timestamp']}, stale={snapshot['stale']}). Spread: unavailable.", [{"tool": "get_market_snapshot", "arguments": {"symbol": symbol}, "result": snapshot}])
        if lowered in {"summary", "daily summary"}:
            result = self.tools.write_daily_summary()
            return AgentResponse(f"Daily summary written to `{result['summary_path']}`.", [{"tool": "write_daily_summary", "arguments": {}, "result": result}])
        match = self.ANALYZE.search(message)
        if match:
            args = match.groupdict()
            arguments = {"symbol": args["symbol"], "direction": args["direction"].lower(),
                         "entry": float(args["entry"]), "stop": float(args["stop"]),
                         "target": float(args["target"]) if args["target"] else None,
                         "size": float(args["size"]) if args["size"] else None}
            result = self.tools.analyze_trade(**arguments)
            return AgentResponse(self._render_analysis(result), [{"tool": "analyze_trade", "arguments": arguments, "result": result}])
        return AgentResponse("I couldn't map that request to a supported tool. Try `help` for command formats.", [])

    @staticmethod
    def _help() -> str:
        return """Commands:
- `account`
- `analyze EURUSD=X long entry 1.0850 stop 1.0830 target 1.0910`
- `analyze AAPL long entry 200 stop 198 target 205 size 10`
- `summary`

This local MVP is read-only. It uses Yahoo Finance market data and a manual account-state file; it has no broker or LLM connection and never submits orders."""

    @staticmethod
    def _render_account(account: dict) -> str:
        positions = account.get("positions", [])
        lines = "\n".join(f"- {p['symbol']} {p['direction']} size={p['size']} entry={p['entry']} stop={p.get('stop')} target={p.get('target')}" for p in positions) or "- No open positions"
        return ("## Account\n\n"
                f"- Equity: {account['equity']:.2f}\n- Balance: {account['balance']:.2f}\n"
                f"- Unrealized P/L: {account['unrealized_pnl']:.2f}\n- Realized P/L today: {account['realized_pnl_today']:.2f}\n"
                f"- Trades today: {account['trades_today']}\n\n## Positions\n\n{lines}")

    @staticmethod
    def _render_analysis(result: dict) -> str:
        risk, confluence = result["risk"], result["confluence"]
        violations = "\n".join(f"- **{v['code']}** ({v['severity']}): {v['message']}" for v in risk["violations"]) or "- No violations"
        factors = "\n".join(f"- {f['name']}: **{f['state']}** — {f['evidence']}" for f in confluence["factors"])
        return ("## Trade analysis\n\n"
                f"- Market price: `{result['market']['price']}` ({result['market']['source']}; {result['market']['timestamp']})\n"
                f"- Risk status: **{risk['status'].upper()}**; allowed: **{risk['allowed']}**\n"
                f"- Suggested size: `{risk['position_size']}`\n- Risk: `{risk['risk_pct']:.3f}%`\n"
                f"- Reward/risk: `{risk['reward_risk']}`\n- Confluence: **{confluence['verdict'].upper()}** ({confluence['score']}/{confluence['max_score']})\n\n"
                f"### Risk checks\n{violations}\n\n### Confluence evidence\n{factors}\n\n"
                f"Obsidian note: `{result['obsidian_note']}`\n\n"
                f"Monitoring registered: **{result['monitoring']}**. No order was submitted. "
                "Generic sizing does not account for broker contract multipliers, commissions, or conversion rates.")
