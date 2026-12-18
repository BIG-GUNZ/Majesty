from __future__ import annotations
import pandas as pd
from .broker import PaperBroker
from .engine import build
from .strategies import make_strategy


def run_backtest(cfg: dict, df: pd.DataFrame, symbol: str = "TEST"):
    broker, eng = build(cfg, [i for i in cfg["instruments"] if i["symbol"] == symbol])
    strat = eng.strategies.get(symbol, eng.strategy)
    lookback = max(strat.warmup * 5, 300)
    curve = []
    for i in range(strat.warmup, len(df)):
        eng.on_bar(symbol, df.index[i], df.iloc[i], df.iloc[max(0, i + 1 - lookback): i + 1])
        curve.append((df.index[i], eng.equity()))
    # close anything still open at the last price so results are realised
    if symbol in broker.positions:
        broker.close(symbol, float(df["close"].iloc[-1]), df.index[-1], "end")
    return broker, pd.Series(dict(curve)), eng


def summarize(cfg, broker, curve, df):
    start = cfg["starting_cash"]
    end = broker.cash
    dd = ((curve - curve.cummax()) / curve.cummax()).min() if len(curve) else 0
    wins = [t["pnl"] for t in broker.trades if t["pnl"] > 0]
    losses = [-t["pnl"] for t in broker.trades if t["pnl"] <= 0]
    first = df["close"].iloc[0]
    return {
        "bars": len(df),
        "trades": len(broker.trades),
        "win_rate_%": round(100 * len(wins) / len(broker.trades), 1) if broker.trades else 0,
        "profit_factor": round(sum(wins) / sum(losses), 2) if losses and sum(losses) > 0 else None,
        "return_%": round(100 * (end / start - 1), 2),
        "buy_and_hold_%": round(100 * (df["close"].iloc[-1] / first - 1), 2),
        "max_drawdown_%": round(100 * dd, 2),
        "final_equity": round(end, 2),
    }
