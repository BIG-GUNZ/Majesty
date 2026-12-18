"""Simulated broker: fills orders locally with fees and slippage. No real money."""
from __future__ import annotations
from dataclasses import dataclass, asdict


@dataclass
class Position:
    symbol: str
    qty: float            # signed: >0 long, <0 short
    entry: float
    stop: float | None
    take_profit: float | None
    opened: str
    entry_fee: float = 0.0


class PaperBroker:
    def __init__(self, cash: float = 10000.0, fee_bps: float = 10.0, slippage_bps: float = 5.0):
        self.cash = float(cash)
        self.start_cash = float(cash)
        self.fee = fee_bps / 10000
        self.slip = slippage_bps / 10000
        self.positions: dict[str, Position] = {}
        self.trades: list[dict] = []
        self.costs: dict[str, tuple[float, float]] = {}  # symbol -> (fee, slippage)

    def _c(self, symbol):
        return self.costs.get(symbol, (self.fee, self.slip))

    def _px(self, price, side_qty, symbol=None):
        """Fill price is always slightly worse than quoted (buy higher, sell lower)."""
        slip = self._c(symbol)[1]
        return price * (1 + slip) if side_qty > 0 else price * (1 - slip)

    def open(self, symbol, qty, price, ts, stop=None, take_profit=None):
        if symbol in self.positions:
            raise ValueError(f"already in a position on {symbol}")
        if qty == 0:
            return None
        fill = self._px(price, qty, symbol)
        fee = abs(qty) * fill * self._c(symbol)[0]
        self.cash -= qty * fill + fee
        pos = Position(symbol, qty, fill, stop, take_profit, str(ts), fee)
        self.positions[symbol] = pos
        return pos

    def close(self, symbol, price, ts, reason="signal"):
        pos = self.positions.pop(symbol, None)
        if pos is None:
            return None
        fill = self._px(price, -pos.qty, symbol)
        fee = abs(pos.qty) * fill * self._c(symbol)[0]
        self.cash += pos.qty * fill - fee
        pnl = (fill - pos.entry) * pos.qty - pos.entry_fee - fee
        trade = {
            "symbol": symbol, "side": "long" if pos.qty > 0 else "short",
            "qty": abs(pos.qty), "entry": pos.entry, "exit": fill,
            "opened": pos.opened, "closed": str(ts), "pnl": pnl, "reason": reason,
        }
        self.trades.append(trade)
        return trade

    def check_exits(self, symbol, ts, bar):
        """Apply stop-loss / take-profit using the bar's range. Stop wins if both hit."""
        pos = self.positions.get(symbol)
        if pos is None:
            return None
        o, h, l = float(bar["open"]), float(bar["high"]), float(bar["low"])
        if pos.qty > 0:
            if pos.stop is not None and l <= pos.stop:
                return self.close(symbol, min(o, pos.stop), ts, "stop")
            if pos.take_profit is not None and h >= pos.take_profit:
                return self.close(symbol, max(o, pos.take_profit), ts, "take_profit")
        else:
            if pos.stop is not None and h >= pos.stop:
                return self.close(symbol, max(o, pos.stop), ts, "stop")
            if pos.take_profit is not None and l <= pos.take_profit:
                return self.close(symbol, min(o, pos.take_profit), ts, "take_profit")
        return None

    def equity(self, prices: dict[str, float]) -> float:
        return self.cash + sum(p.qty * prices.get(s, p.entry) for s, p in self.positions.items())

    def to_dict(self):
        return {"cash": self.cash, "start_cash": self.start_cash, "trades": self.trades,
                "positions": {s: asdict(p) for s, p in self.positions.items()}}

    def load_dict(self, d):
        self.cash = d["cash"]
        self.start_cash = d.get("start_cash", self.start_cash)
        self.trades = d.get("trades", [])
        self.positions = {s: Position(**p) for s, p in d.get("positions", {}).items()}
