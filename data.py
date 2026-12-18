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


import json, urllib.parse, urllib.request

_YF_INTERVAL = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "60m", "1d": "1d"}
_YF_RANGE = {"1m": "7d", "5m": "60d", "15m": "60d", "30m": "60d", "1h": "60d", "1d": "5y"}


def _get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MajestyBot/1.0)",
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class CCXTFeed:
    """Crypto candles straight from Kraken's public API (no keys, no extra libraries)."""
    def __init__(self, exchange="kraken", symbol="BTC/USD", timeframe="1h", **_):
        if exchange != "kraken":
            raise ValueError("this lightweight version supports exchange: kraken only")
        self.pair, self.tf = symbol.replace("/", "").replace("BTC", "XBT"), timeframe

    def fetch(self, limit=500):
        d = _get_json(f"https://api.kraken.com/0/public/OHLC?pair={self.pair}&interval={TF_SECONDS[self.tf] // 60}")
        if d.get("error"):
            raise ValueError("Kraken: " + ", ".join(d["error"]))
        rows = next(v for k, v in d["result"].items() if k != "last")
        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "vwap", "volume", "count"])
        df.index = pd.to_datetime(df.pop("ts").astype(float), unit="s", utc=True)
        return df[["open", "high", "low", "close", "volume"]].astype(float).tail(limit)


class YFinanceFeed:
    """Forex / stocks candles straight from Yahoo's chart API (no extra libraries)."""
    def __init__(self, symbol="AAPL", timeframe="1h", **_):
        self.symbol, self.tf = symbol, timeframe

    def fetch(self, limit=500):
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(self.symbol, safe="")
               + f"?interval={_YF_INTERVAL[self.tf]}&range={_YF_RANGE[self.tf]}")
        d = _get_json(url)
        res = d["chart"]["result"]
        if not res:
            raise ValueError("Yahoo: " + str(d["chart"].get("error")))
        r, q = res[0], res[0]["indicators"]["quote"][0]
        df = pd.DataFrame({"open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"],
                           "volume": q.get("volume") or [0] * len(r["timestamp"])},
                          index=pd.to_datetime(r["timestamp"], unit="s", utc=True))
        df = df.dropna(subset=["open", "high", "low", "close"])
        df["volume"] = df["volume"].fillna(0)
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
