"""Position sizing: risk a fixed fraction of equity per trade, capped by position size."""


def position_size(equity: float, price: float, stop_loss_pct: float,
                  risk_per_trade: float, max_position_pct: float) -> float:
    if price <= 0 or stop_loss_pct <= 0:
        return 0.0
    by_risk = (equity * risk_per_trade) / (price * stop_loss_pct)
    by_cap = (equity * max_position_pct) / price
    return max(0.0, min(by_risk, by_cap))
