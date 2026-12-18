"""Runs the strategy arena continuously in a background thread and exposes a JSON snapshot."""
from __future__ import annotations
import json, logging, os, threading, time
import pandas as pd
from .arena import Arena
from .data import make_feed

log = logging.getLogger("bot")


class Service:
    def __init__(self, cfg):
        self.cfg, self.arena = cfg, Arena(cfg)
        self.path = cfg["arena"]["state_file"]
        self.lock, self.started, self.loops = threading.Lock(), time.time(), 0
        self.stage, self.thread = 'starting', None
        self.insts = {i["symbol"]: i for i in cfg["instruments"]}
        self.feeds, self.last_ts, self.candles, self.prices = {}, {}, {}, {}
        self.status = {s: {"ok": None, "error": "", "last_bar": ""} for s in self.insts}
        if os.path.exists(self.path):
            try:
                s = json.load(open(self.path))
                self.arena.load(s["parts"])
                self.last_ts = {k: pd.Timestamp(v) for k, v in s["last_ts"].items()}
                log.info("Resumed from %s", self.path)
            except Exception as e:
                log.warning("Could not resume: %s", e)

    def step(self):
        a = self.arena
        for sym, inst in self.insts.items():
            try:
                self.stage = f'fetching {sym}'
                feed = self.feeds.get(sym) or self.feeds.setdefault(sym, make_feed(inst))
                full = feed.fetch(a.lookback + 50)
                df = full.iloc[:-1]                      # drop the still-forming bar
                if df.empty:
                    raise ValueError("no price data returned")
                last = self.last_ts.get(sym)
                new = df[df.index > last] if last is not None else df.iloc[-1:]
                with self.lock:
                    for ts, bar in new.iterrows():
                        a.on_bar(sym, ts, bar, df.loc[:ts].tail(a.lookback))
                        self.last_ts[sym] = ts
                    self.prices[sym] = float(full["close"].iloc[-1])
                    self.candles[sym] = [[int(t.timestamp()), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])]
                                         for t, r in df.tail(120).iterrows()]
                self.status[sym] = {"ok": True, "error": "", "last_bar": str(df.index[-1])}
            except Exception as e:
                log.warning("Feed %s failed: %s", sym, e)
                self.status[sym] = {"ok": False, "error": str(e)[:160], "last_bar": self.status[sym]["last_bar"]}

    def save(self):
        with self.lock:
            d = {"parts": self.arena.dump(), "last_ts": {k: str(v) for k, v in self.last_ts.items()}}
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        json.dump(d, open(self.path + ".tmp", "w")); os.replace(self.path + ".tmp", self.path)

    def loop(self):
        while True:
            try:
                self.step(); self.stage = 'saving'; self.save(); self.loops += 1; self.stage = 'waiting for next round'
            except Exception:
                log.exception("loop error")
            time.sleep(self.cfg["poll_seconds"])

    def snapshot(self):
        with self.lock:
            accts = {}
            for n, (b, e, curve) in self.arena.parts.items():
                c = curve[-1500:][::5] if len(curve) > 300 else curve
                accts[n] = {"equity": round(e.equity(), 2), "cash": round(b.cash, 2), "curve": [round(x, 2) for x in c],
                            "trades": b.trades[-40:],
                            "positions": [{"symbol": p.symbol, "qty": p.qty, "entry": p.entry, "stop": p.stop,
                                           "tp": p.take_profit, "opened": p.opened} for p in b.positions.values()],
                            "halted": e.halted}
            return {"updated": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()), "uptime_s": int(time.time() - self.started),
                    "start_cash": self.cfg["starting_cash"], "loops": self.loops, "stage": self.stage, "thread_alive": bool(self.thread and self.thread.is_alive()), "prices": self.prices,
                    "markets": {s: i["market"] for s, i in self.insts.items()}, "status": self.status,
                    "candles": self.candles, "leaderboard": self.arena.leaderboard(), "accounts": accts}
