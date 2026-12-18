"""Market data feeds. Public data only, so no API keys are needed for paper trading."""
from __future__ import annotations
import time
import numpy as np
import pandas as pd

TF_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}
YF_PERIOD = {"1m": "7d", "5m": "60d", "15m": "60d", "30m": "60d", "1h": "730d", "1d": "5y"}


class SyntheticFeed:
    """Fake trending/ranging market for testing the machinery offline."""
    def __init__(self, n=3000, seed=1, start=100.0, timeframe="1h", **_):
        self.n, self.seed, self.start, self.tf = n, seed, start, timeframe

    def fetch(self, limit=3000):
        rng = np.random.default_rng(self.seed)
        n = max(limit, self.n)
        drift = np.zeros(n)
        i = 0
        while i < n:
            L = int(rng.integers(100, 400))
            drift[i:i + L] = rng.choice([-0.0006, 0.0, 0.0008])
            i += L
        close = self.start * np.exp(np.cumsum(drift + rng.normal(0, 0.006, n)))
        open_ = np.concatenate([[self.start], close[:-1]])
        high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.002, n)))
        low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.002, n)))
        idx = pd.date_range("2024-01-01", periods=n, freq=f"{TF_SECONDS[self.tf]}s", tz="UTC")
        return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                             "volume": rng.uniform(100, 1000, n)}, index=idx)


class CCXTFeed:
    """Crypto OHLCV from any ccxt exchange (100+ supported) via public endpoints."""
    def __init__(self, exchange="kraken", symbol="BTC/USD", timeframe="1h", **_):
        import ccxt
        self.ex = getattr(ccxt, exchange)({"enableRateLimit": True})
        self.symbol, self.tf = symbol, timeframe

    def fetch(self, limit=500):
        step = TF_SECONDS[self.tf] * 1000
        since = int(time.time() * 1000) - limit * step
        rows = []
        while True:
            batch = self.ex.fetch_ohlcv(self.symbol, self.tf, since=since, limit=720)
            if not batch:
                break
            rows += batch
            nxt = batch[-1][0] + step
            if nxt <= since or len(batch) < 2 or nxt > time.time() * 1000:
                break
            since = nxt
        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
        df = df.drop_duplicates("ts")
        df.index = pd.to_datetime(df.pop("ts"), unit="ms", utc=True)
        return df.tail(limit)


class YFinanceFeed:
    """Stocks, ETFs, forex (e.g. EURUSD=X), indices and more from Yahoo Finance."""
    def __init__(self, symbol="AAPL", timeframe="1h", **_):
        self.symbol, self.tf = symbol, timeframe

    def fetch(self, limit=500):
        import yfinance as yf
        df = yf.download(self.symbol, period=YF_PERIOD[self.tf], interval=self.tf,
                         progress=False, auto_adjust=True)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df.columns = [c.lower() for c in df.columns]
        df = df[["open", "high", "low", "close", "volume"]].dropna()
        if df.index.tz is None:
            df.index = df.index.tz_localize("UTC")
        return df.tail(limit)


def make_feed(inst: dict):
    src = inst["source"]
    if src == "ccxt":
        return CCXTFeed(**{k: v for k, v in inst.items() if k in ("exchange", "symbol", "timeframe")})
    if src == "yfinance":
        return YFinanceFeed(**{k: v for k, v in inst.items() if k in ("symbol", "timeframe")})
    if src == "synthetic":
        return SyntheticFeed(**inst)
    raise ValueError(f"unknown source {src}")
