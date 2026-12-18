"""Strategy arena: every contender strategy trades the same markets in its own paper account.
After enough trades the arena names the best strategy overall and per market."""
from __future__ import annotations
import json, logging, os, time
import pandas as pd
from .data import make_feed, SyntheticFeed
from .engine import build

log = logging.getLogger("bot")


def cname(s):
    p = ",".join(f"{k}={v}" for k, v in s.get("params", {}).items())
    return f"{s['name']}:{p}" if p else s["name"]


def stats(trades, start):
    w = [t["pnl"] for t in trades if t["pnl"] > 0]
    l = [-t["pnl"] for t in trades if t["pnl"] <= 0]
    return {"trades": len(trades), "win_rate": round(100 * len(w) / len(trades), 1) if trades else 0,
            "profit_factor": round(sum(w) / sum(l), 2) if l and sum(l) > 0 else None,
            "pnl_pct": round(100 * sum(t["pnl"] for t in trades) / start, 2)}


class Arena:
    def __init__(self, cfg):
        self.cfg, a = cfg, cfg["arena"]
        self.min_trades = a.get("min_trades", 20)
        insts = [{k: v for k, v in i.items() if k != "strategy"} for i in cfg["instruments"]]
        self.market = {i["symbol"]: i["market"] for i in cfg["instruments"]}
        self.strats, self.parts = {}, {}
        for s in a["contenders"]:
            broker, eng = build({**cfg, "strategy": s}, insts)
            self.strats[cname(s)] = s
            self.parts[cname(s)] = (broker, eng, [])
        w = max(e.strategy.warmup for _, e, _ in self.parts.values())
        self.warmup, self.lookback = w, max(300, 5 * w)

    def on_bar(self, sym, ts, bar, hist):
        for broker, eng, curve in self.parts.values():
            eng.on_bar(sym, ts, bar, hist)
            curve.append(eng.equity())

    def leaderboard(self):
        start, rows = self.cfg["starting_cash"], []
        for name, (b, e, curve) in self.parts.items():
            cv = pd.Series(curve or [start])
            dd = float(((cv - cv.cummax()) / cv.cummax()).min() * 100)
            r = {"name": name, **stats(b.trades, start), "return_pct": round((e.equity() / start - 1) * 100, 2),
                 "max_dd_pct": round(dd, 2)}
            r["score"] = round(r["return_pct"] - 0.5 * abs(r["max_dd_pct"]), 2)   # reward return, punish drops
            r["markets"] = {m: stats([t for t in b.trades if self.market.get(t["symbol"]) == m], start)
                            for m in sorted(set(self.market.values()))}
            rows.append(r)
        ok = [r for r in rows if r["trades"] >= self.min_trades and r["return_pct"] > 0]
        best = max(ok, key=lambda r: r["score"])["name"] if ok else None
        bym = {}
        for m in sorted(set(self.market.values())):
            c = [r for r in rows if r["markets"][m]["trades"] >= self.min_trades and r["markets"][m]["pnl_pct"] > 0]
            bym[m] = max(c, key=lambda r: r["markets"][m]["pnl_pct"])["name"] if c else None
        return {"updated": time.strftime("%Y-%m-%d %H:%M:%S"), "min_trades": self.min_trades,
                "best_overall": best, "best_by_market": bym, "contenders": rows}

    def finish(self, path="arena.json"):
        lb = self.leaderboard()
        json.dump(lb, open(path, "w"), indent=2)
        print(report(lb, self.strats))
        return lb

    def dump(self):
        return {n: {"broker": b.to_dict(), "pending": e.pending, "peak": e.peak, "halted": e.halted,
                    "last_price": e.last_price, "curve": c[-5000:]} for n, (b, e, c) in self.parts.items()}

    def load(self, d):
        for n, s in d.items():
            if n in self.parts:
                b, e, c = self.parts[n]
                b.load_dict(s["broker"]); e.pending, e.peak, e.halted, e.last_price = s["pending"], s["peak"], s["halted"], s["last_price"]
                c[:] = s["curve"]


def report(lb, strats):
    L = ["", "=== STRATEGY ARENA ===", f"{'Strategy':<32}{'Return':>8}{'Drop':>8}{'Trades':>8}{'Win%':>7}{'PF':>6}{'Score':>8}"]
    for r in sorted(lb["contenders"], key=lambda r: -r["score"]):
        L.append(f"{r['name']:<32}{r['return_pct']:>7}%{r['max_dd_pct']:>7}%{r['trades']:>8}{r['win_rate']:>7}{str(r['profit_factor']):>6}{r['score']:>8}")
    L.append("")
    if lb["best_overall"]:
        L.append(f"Best overall: {lb['best_overall']}")
    else:
        L.append(f"No winner yet: a strategy needs {lb['min_trades']}+ trades and a profit before it can be crowned.")
    for m, n in lb["best_by_market"].items():
        L.append(f"Best in {m}: {n or 'no winner yet'}")
        if n:
            L.append(f"   suggested config ->  strategy: {json.dumps(strats[n])}")
    return "\n".join(L)


def backtest_arena(cfg, synthetic=False, bars=1500):
    arena = Arena(cfg)
    for n, inst in enumerate(cfg["instruments"]):
        df = (SyntheticFeed(n=bars, seed=n + 1) if synthetic else make_feed(inst)).fetch(bars)
        sym = inst["symbol"]
        for i in range(arena.warmup, len(df)):
            arena.on_bar(sym, df.index[i], df.iloc[i], df.iloc[max(0, i + 1 - arena.lookback): i + 1])
        for b, _, _ in arena.parts.values():
            if sym in b.positions:
                b.close(sym, float(df["close"].iloc[-1]), df.index[-1], "end")
    return arena


def run_arena(cfg):
    arena, path, last_ts, loops = Arena(cfg), cfg["arena"].get("state_file", "arena_state.json"), {}, 0
    if os.path.exists(path):
        s = json.load(open(path)); arena.load(s["parts"]); last_ts = {k: pd.Timestamp(v) for k, v in s["last_ts"].items()}
        log.info("Resumed arena from %s", path)
    feeds = {i["symbol"]: make_feed(i) for i in cfg["instruments"]}
    try:
        while True:
            for sym, feed in feeds.items():
                try:
                    df = feed.fetch(arena.lookback + 50).iloc[:-1]
                    if df.empty:
                        continue
                    last = last_ts.get(sym)
                    for ts, bar in (df[df.index > last] if last is not None else df.iloc[-1:]).iterrows():
                        arena.on_bar(sym, ts, bar, df.loc[:ts].tail(arena.lookback)); last_ts[sym] = ts
                except Exception as e:
                    log.exception("Error on %s: %s", sym, e)
            json.dump({"parts": arena.dump(), "last_ts": {k: str(v) for k, v in last_ts.items()}}, open(path, "w"))
            lb = arena.leaderboard(); json.dump(lb, open("arena.json", "w"), indent=2)
            loops += 1
            if loops % 12 == 1:
                print(report(lb, arena.strats))
            time.sleep(cfg["poll_seconds"])
    except KeyboardInterrupt:
        print(report(arena.leaderboard(), arena.strats))
