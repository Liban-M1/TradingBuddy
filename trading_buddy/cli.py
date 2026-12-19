from __future__ import annotations

import argparse
import sys

from .agent import HermesAgent
from .broker import ManualBroker
from .confluence import ConfluenceEngine
from .market_data import YahooMarketData
from .monitor import SetupMonitor
from .obsidian import ObsidianWriter
from .risk import RiskEngine
from .settings import Settings
from .setup_store import SetupStore
from .tools import TradingBuddyTools


def build_components(settings: Settings):
    market_data = YahooMarketData(settings)
    broker = ManualBroker(settings)
    obsidian = ObsidianWriter(settings)
    setup_store = SetupStore(settings.get("monitor", "state_path", default="active_setups.json"))
    risk = RiskEngine(settings)
    confluence = ConfluenceEngine(settings)
    tools = TradingBuddyTools(settings, market_data, broker, risk, confluence, obsidian, setup_store)
    return tools, SetupMonitor(settings, market_data, broker, obsidian, setup_store)


def main() -> None:
    parser = argparse.ArgumentParser(description="TradingBuddy — read-only trading safety assistant")
    parser.add_argument("message", nargs="?", help="Command or trade analysis request")
    parser.add_argument("--config", default="config.yaml", help="YAML configuration file")
    parser.add_argument("--monitor", action="store_true", help="Run one monitoring pass")
    parser.add_argument("--watch", action="store_true", help="Continuously poll setups and manual positions")
    args = parser.parse_args()
    try:
        settings = Settings(args.config)
        tools, monitor = build_components(settings)
        if args.monitor or args.watch:
            if args.watch:
                print("TradingBuddy monitor running in read-only mode. Press Ctrl+C to stop.")
                monitor.run_forever()
            else:
                paths = monitor.run_once()
                print(f"Monitoring pass complete. {len(paths)} new alert(s).")
                for path in paths:
                    print(path)
            return
        agent = HermesAgent(tools)
        if args.message:
            print(agent.run(args.message).text)
            return
        print("TradingBuddy — read-only mode. Type `help` for commands; `quit` to exit.\n")
        while True:
            try:
                message = input("buddy> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if message.lower() in {"exit", "quit"}:
                break
            if not message:
                continue
            try:
                print(agent.run(message).text, "\n")
            except Exception as exc:
                print(f"Request failed safely: {exc}\n", file=sys.stderr)
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        print(f"TradingBuddy could not start: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
