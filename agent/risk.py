"""Risk manager: position sizing and hard kill switches."""


class RiskHalt(Exception):
    pass


def position_size(equity, entry_price, stop_price, cfg):
    """Whole shares such that a stop-out loses at most the risk budget,
    and the position never exceeds the max position percentage."""
    if entry_price <= 0 or stop_price <= 0 or stop_price >= entry_price:
        raise ValueError("stop must be positive and below entry for a long")
    risk_budget = equity * cfg["max_risk_per_trade_pct"] / 100.0
    per_share_risk = entry_price - stop_price
    by_risk = int(risk_budget // per_share_risk)
    max_value = equity * cfg["max_position_pct"] / 100.0
    by_value = int(max_value // entry_price)
    return max(0, min(by_risk, by_value))


def check_can_trade(equity, peak_equity, day_start_equity, open_positions, cfg):
    """Raise RiskHalt if any hard limit is breached."""
    if peak_equity > 0:
        drawdown_pct = (peak_equity - equity) / peak_equity * 100.0
        if drawdown_pct >= cfg["drawdown_kill_switch_pct"]:
            raise RiskHalt(
                f"drawdown {drawdown_pct:.2f}% hit kill switch "
                f"{cfg['drawdown_kill_switch_pct']}%"
            )
    if day_start_equity > 0:
        day_loss_pct = (day_start_equity - equity) / day_start_equity * 100.0
        if day_loss_pct >= cfg["daily_loss_limit_pct"]:
            raise RiskHalt(
                f"daily loss {day_loss_pct:.2f}% hit limit "
                f"{cfg['daily_loss_limit_pct']}%"
            )
    if open_positions >= cfg["max_open_positions"]:
        raise RiskHalt("max open positions reached")
    return True
