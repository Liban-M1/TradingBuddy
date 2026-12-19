from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pandas as pd

from trading_buddy.market_data import YahooMarketData


def test_snapshot_uses_supported_intraday_history_and_builds_indicators(monkeypatch):
    intervals = []
    now = datetime.now(timezone.utc)
    index = pd.date_range(end=now, periods=80, freq="5min")
    values = [100 + i * 0.1 for i in range(len(index))]
    frame = pd.DataFrame({
        "Open": values, "High": [v + 0.2 for v in values],
        "Low": [v - 0.2 for v in values], "Close": values,
        "Volume": [1000] * len(values),
    }, index=index)

    def fake_download(symbol, period, interval, **kwargs):
        intervals.append((symbol, period, interval))
        return frame.copy()

    monkeypatch.setattr("trading_buddy.market_data.yf.download", fake_download)
    settings = SimpleNamespace(get=lambda *keys, default=None: {
        ("market",): {"context_timeframe": "1h", "execution_timeframe": "5m", "history_period": "6mo"}
    }.get(keys, default))
    snapshot = YahooMarketData(settings).snapshot("abc")
    assert intervals == [("ABC", "6mo", "1h"), ("ABC", "60d", "5m")]
    assert snapshot.symbol == "ABC"
    assert snapshot.price == values[-1]
    assert snapshot.context["ema_fast"] is not None
    assert snapshot.execution["rsi"] is not None
    assert not snapshot.stale
