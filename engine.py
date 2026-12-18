"""Core loop logic shared by backtesting and paper trading (so results match).

Per new closed bar:
  1. check stop-loss / take-profit hits inside the bar
  2. apply risk limits (daily loss pause, max-drawdown kill switch)
  3. execute the signal from the PREVIOUS bar at this bar's open (no look-ahead)
  4. compute a new signal from history including this bar
"""
from __future__ import annotations
import logging
from .risk import position_size

log = logging.getLogger("bot")


class Engine:
    def __init__(self, cfg, broker, strategy):
        self.cfg, self.r = cfg, cfg["risk"]
        self.broker, self.strategy = broker, strategy
        self.sym_risk: dict = {}
        self.strategies: dict = {}
        self.pending: dict[str, int | None] = {}
        self.last_price: dict[str, float] = {}
        self.day = None
        self.day_start_equity = broker.cash
        self.paused_today = False
        self.peak = broker.cash
        self.halted = False

    def equity(self):
        return self.broker.equity(self.last_price)

    def _risk_checks(self, ts):
        eq = self.equity()
        day = ts.date()
        if day != self.day:
            self.day, self.day_start_equity, self.paused_today = day, eq, False
        self.peak = max(self.peak, eq)
        if not self.paused_today and eq <= self.day_start_equity * (1 - self.r["max_daily_loss"]):
            self.paused_today = True
            log.warning("Daily loss limit hit: no new entries until tomorrow")
        if not self.halted and eq <= self.peak * (1 - self.r["max_drawdown"]):
            self.halted = True
            log.error("MAX DRAWDOWN hit: closing everything and halting")

    def on_bar(self, symbol, ts, bar, history):
        self.broker.check_exits(symbol, ts, bar)
        self._risk_checks(ts)
        if self.halted and symbol in self.broker.positions:
            self.broker.close(symbol, float(bar["open"]), ts, "halt")
        desired = self.pending.pop(symbol, None)
        if desired is not None and not self.halted:
            self._rebalance(symbol, ts, float(bar["open"]), desired)
        self.last_price[symbol] = float(bar["close"])
        self.pending[symbol] = self.strategies.get(symbol, self.strategy).signal(history)

    def _rebalance(self, symbol, ts, price, desired):
        r = {**self.r, **self.sym_risk.get(symbol, {})}
        if not r.get("allow_short", False) and desired < 0:
            desired = 0
        pos = self.broker.positions.get(symbol)
        current = 0 if pos is None else (1 if pos.qty > 0 else -1)
        if desired == current:
            return
        if current != 0:
            self.broker.close(symbol, price, ts, "signal")
        if desired == 0 or self.paused_today:
            return
        eq = self.equity()
        qty = position_size(eq, price, r["stop_loss_pct"],
                            r["risk_per_trade"], r["max_position_pct"])
        if desired > 0:  # long: can't spend more cash than we have
            qty = min(qty, self.broker.cash / (price * (1 + sum(self.broker._c(symbol)))))
        if qty <= 0:
            return
        sl, tp = r["stop_loss_pct"], r.get("take_profit_pct")
        stop = price * (1 - sl) if desired > 0 else price * (1 + sl)
        target = None if not tp else (price * (1 + tp) if desired > 0 else price * (1 - tp))
        self.broker.open(symbol, qty * desired, price, ts, stop, target)
        log.info("OPEN %s %s qty=%.6f @ %.4f stop=%.4f tp=%s", "LONG" if desired > 0 else "SHORT",
                 symbol, qty, price, stop, f"{target:.4f}" if target else None)


def build(cfg, instruments=None):
    """Create broker + engine, applying each instrument's own costs, risk and strategy."""
    from .broker import PaperBroker
    from .strategies import make_strategy
    broker = PaperBroker(cfg["starting_cash"], cfg["fee_bps"], cfg["slippage_bps"])
    eng = Engine(cfg, broker, make_strategy(cfg["strategy"]))
    for inst in (instruments if instruments is not None else cfg["instruments"]):
        sym = inst["symbol"]
        if "fee_bps" in inst or "slippage_bps" in inst:
            broker.costs[sym] = (inst.get("fee_bps", cfg["fee_bps"]) / 10000,
                                 inst.get("slippage_bps", cfg["slippage_bps"]) / 10000)
        if "risk" in inst:
            eng.sym_risk[sym] = inst["risk"]
        if "strategy" in inst:
            eng.strategies[sym] = make_strategy(inst["strategy"])
    return broker, eng
