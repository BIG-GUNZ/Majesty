"""Strategies return a desired position: +1 long, -1 short, 0 flat, None = no opinion (hold)."""
from __future__ import annotations
import pandas as pd


class SMACross:
    def __init__(self, fast=20, slow=50):
        assert fast < slow
        self.fast, self.slow = int(fast), int(slow)
        self.warmup = self.slow + 1

    def signal(self, df: pd.DataFrame):
        c = df["close"]
        if len(c) < self.slow:
            return None
        f, s = c.rolling(self.fast).mean().iloc[-1], c.rolling(self.slow).mean().iloc[-1]
        return 1 if f > s else -1


class RSIReversion:
    def __init__(self, period=14, oversold=30, overbought=70):
        self.period, self.lo, self.hi = int(period), oversold, overbought
        self.warmup = self.period * 3

    def signal(self, df: pd.DataFrame):
        c = df["close"]
        if len(c) < self.warmup:
            return None
        d = c.diff()
        up = d.clip(lower=0).ewm(alpha=1 / self.period, adjust=False).mean()
        dn = (-d.clip(upper=0)).ewm(alpha=1 / self.period, adjust=False).mean()
        rsi = 100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1]) if dn.iloc[-1] != 0 else 100.0
        if rsi < self.lo:
            return 1
        if rsi > self.hi:
            return -1
        return None


class Breakout:
    """Donchian channel: long on a new N-bar high, short on a new N-bar low."""
    def __init__(self, lookback=40):
        self.n = int(lookback)
        self.warmup = self.n + 2

    def signal(self, df: pd.DataFrame):
        if len(df) < self.n + 1:
            return None
        prev = df.iloc[-(self.n + 1):-1]
        close = df["close"].iloc[-1]
        if close > prev["high"].max():
            return 1
        if close < prev["low"].min():
            return -1
        return None


REGISTRY = {"sma_cross": SMACross, "rsi_reversion": RSIReversion, "breakout": Breakout}


def make_strategy(cfg: dict):
    return REGISTRY[cfg["name"]](**cfg.get("params", {}))
