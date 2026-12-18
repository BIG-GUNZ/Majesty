"""Paper-trading loop: polls live market data, trades on simulated money, saves state."""
from __future__ import annotations
import json, logging, os, time
import pandas as pd
from .broker import PaperBroker
from .data import make_feed
from .engine import Engine, build
from .strategies import make_strategy

log = logging.getLogger("bot")


def _sym(inst):
    return inst["symbol"]


def save_state(cfg, broker, eng, last_ts):
    state = {"broker": broker.to_dict(), "last_ts": {k: str(v) for k, v in last_ts.items()},
             "pending": eng.pending, "peak": eng.peak, "halted": eng.halted,
             "last_price": eng.last_price}
    tmp = cfg["state_file"] + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, cfg["state_file"])
    if broker.trades:
        pd.DataFrame(broker.trades).to_csv(cfg["trades_file"], index=False)


def run_paper(cfg):
    broker, eng = build(cfg)
    last_ts: dict[str, pd.Timestamp] = {}
    if os.path.exists(cfg["state_file"]):
        s = json.load(open(cfg["state_file"]))
        broker.load_dict(s["broker"])
        last_ts = {k: pd.Timestamp(v) for k, v in s["last_ts"].items()}
        eng.pending, eng.peak, eng.halted = s["pending"], s["peak"], s["halted"]
        eng.last_price = s["last_price"]
        log.info("Resumed from %s", cfg["state_file"])
    feeds = {_sym(i): make_feed(i) for i in cfg["instruments"]}
    lookback = max(300, 5 * max(s.warmup for s in [eng.strategy, *eng.strategies.values()]))
    log.info("Paper trading started. Equity: %.2f", eng.equity())
    try:
        while True:
            for sym, feed in feeds.items():
                try:
                    df = feed.fetch(lookback + 50).iloc[:-1]   # drop the still-forming bar
                    if df.empty:
                        continue
                    last = last_ts.get(sym)
                    new = df[df.index > last] if last is not None else df.iloc[-1:]
                    for ts, bar in new.iterrows():
                        eng.on_bar(sym, ts, bar, df.loc[:ts].tail(lookback))
                        last_ts[sym] = ts
                except Exception as e:  # one bad feed shouldn't kill the bot
                    log.exception("Error on %s: %s", sym, e)
            save_state(cfg, broker, eng, last_ts)
            log.info("Equity %.2f | cash %.2f | open: %s | trades: %d%s", eng.equity(), broker.cash,
                     {s: round(p.qty, 6) for s, p in broker.positions.items()} or "none",
                     len(broker.trades), " | HALTED" if eng.halted else "")
            time.sleep(cfg["poll_seconds"])
    except KeyboardInterrupt:
        save_state(cfg, broker, eng, last_ts)
        log.info("Stopped. State saved.")
