from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import yfinance as yf

from .models import MarketSnapshot


class MarketDataError(RuntimeError):
    pass


class YahooMarketData:
    """Prototype data source. Yahoo data is not guaranteed live or executable."""
    def __init__(self, settings):
        config = settings.get("market", default={})
        self.context_timeframe = config.get("context_timeframe", "1h")
        self.execution_timeframe = config.get("execution_timeframe", "5m")
        self.period = config.get("history_period", "6mo")
        self.rsi_period = int(config.get("rsi_period", 14))
        self.ema_fast = int(config.get("ema_fast", 20))
        self.ema_slow = int(config.get("ema_slow", 50))
        self.atr_period = int(config.get("atr_period", 14))
        self.max_data_age_seconds = int(config.get("max_data_age_seconds", 900))

    def snapshot(self, symbol: str) -> MarketSnapshot:
        symbol = symbol.strip().upper()
        if not symbol:
            raise ValueError("Symbol cannot be empty")
        context = self._history(symbol, self.context_timeframe)
        execution = self._history(symbol, self.execution_timeframe)
        if context.empty or execution.empty:
            raise MarketDataError(f"No market data received for {symbol}; check symbol and provider availability.")
        price = float(execution["Close"].iloc[-1])
        if not np.isfinite(price) or price <= 0:
            raise MarketDataError(f"Invalid latest price received for {symbol}.")
        context_indicators = self._indicators(context)
        context_indicators["previous_close"] = float(context["Close"].iloc[-2]) if len(context) >= 2 else None
        exec_indicators = self._indicators(execution)
        last_ts = execution.index[-1]
        timestamp = last_ts.to_pydatetime() if hasattr(last_ts, "to_pydatetime") else datetime.now(timezone.utc)
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        stale = (datetime.now(timezone.utc) - timestamp.astimezone(timezone.utc)).total_seconds() > self.max_data_age_seconds
        return MarketSnapshot(symbol, price, context_indicators["previous_close"], None,
                              context_indicators, exec_indicators, timestamp, "Yahoo Finance", stale)

    def _history(self, symbol: str, timeframe: str) -> pd.DataFrame:
        # Yahoo limits 5-minute history to roughly 60 days.
        period = self.period
        intraday_intervals = {"1m", "2m", "5m", "15m", "30m", "90m"}
        if timeframe in intraday_intervals and period in {"60d", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"}:
            period = "60d"
        try:
            data = yf.download(symbol, period=period, interval=timeframe, auto_adjust=False, progress=False, threads=False)
        except Exception as exc:
            raise MarketDataError(f"Market data request failed for {symbol} ({timeframe}): {exc}") from exc
        if isinstance(data.columns, pd.MultiIndex):
            data.columns = data.columns.get_level_values(0)
        if data.empty or "Close" not in data.columns:
            return pd.DataFrame()
        required = [name for name in ("Open", "High", "Low", "Close", "Volume") if name in data.columns]
        return data[required].dropna(subset=["Close"])

    def _indicators(self, frame: pd.DataFrame) -> dict:
        close = frame["Close"].astype(float)
        high = frame["High"].astype(float) if "High" in frame else close
        low = frame["Low"].astype(float) if "Low" in frame else close
        fast = close.ewm(span=self.ema_fast, adjust=False).mean()
        slow = close.ewm(span=self.ema_slow, adjust=False).mean()
        delta = close.diff()
        avg_gain = delta.clip(lower=0).ewm(alpha=1 / self.rsi_period, adjust=False, min_periods=self.rsi_period).mean()
        avg_loss = -delta.clip(upper=0).ewm(alpha=1 / self.rsi_period, adjust=False, min_periods=self.rsi_period).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        rsi = rsi.mask((avg_loss == 0) & (avg_gain > 0), 100.0)
        rsi = rsi.mask((avg_gain == 0) & (avg_loss > 0), 0.0)
        rsi = rsi.mask((avg_gain == 0) & (avg_loss == 0), 50.0)
        previous = close.shift(1)
        true_range = pd.concat([high - low, (high - previous).abs(), (low - previous).abs()], axis=1).max(axis=1)
        atr = true_range.ewm(alpha=1 / self.atr_period, adjust=False, min_periods=self.atr_period).mean()
        last = frame.iloc[-1]
        def finite(value):
            number = float(value)
            return number if np.isfinite(number) else None
        return {
            "last_bar": {
                "timestamp": frame.index[-1].isoformat(), "open": finite(last.get("Open", last["Close"])),
                "high": finite(last.get("High", last["Close"])), "low": finite(last.get("Low", last["Close"])),
                "close": finite(last["Close"]), "volume": finite(last["Volume"]) if "Volume" in frame else None,
            },
            "ema_fast": finite(fast.iloc[-1]), "ema_slow": finite(slow.iloc[-1]),
            "rsi": finite(rsi.iloc[-1]) if pd.notna(rsi.iloc[-1]) else None,
            "atr": finite(atr.iloc[-1]) if pd.notna(atr.iloc[-1]) else None,
        }
