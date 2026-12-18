"""Minimal daily-bar backtester.

Input CSV columns: date,open,high,low,close,volume
Includes slippage (bps) and a flat fee per side. Long only, one
position at a time per symbol. Past performance does not guarantee
future results; treat output as a sanity check, not a promise.

Execution model (deliberately conservative):
- Entry signals are computed on a bar's close and filled at the NEXT
  bar's open, never the same close that produced the signal.
- If a bar gaps through the stop, the fill is the open, not the stop.
- If stop and target are both touched in one bar, the stop is assumed
  to fill first (intrabar order is unknowable from daily bars).
- Equity is marked to market daily, so drawdown includes unrealized
  losses. A position still open at the end is liquidated at the last
  close so its result is not silently dropped.
"""
import csv
import json
import sys

from strategy import Bar, entry_signal, sma
from risk import position_size


def load_bars(path):
    with open(path, newline="") as f:
        return [Bar(r["date"], float(r["open"]), float(r["high"]),
                    float(r["low"]), float(r["close"]),
                    float(r.get("volume") or 0))
                for r in csv.DictReader(f)]


def exit_fill(bar, position, fast_ma_value, held_days, cfg):
    """Return (fill_price_before_slippage, reason) or None."""
    if bar.low <= position["stop"]:
        # Gap through the stop fills at the worse of open/stop.
        return min(bar.open, position["stop"]), "stop"
    if bar.high >= position["target"]:
        return max(bar.open, position["target"]), "target"
    if (fast_ma_value and bar.close < fast_ma_value
            and bar.close > position["entry"]):
        return bar.close, "trend_exit"
    if held_days >= cfg["strategy"]["max_holding_days"]:
        return bar.close, "time_stop"
    return None


def run(bars, cfg, starting_equity=100_000.0):
    slip = cfg["backtest"]["slippage_bps"] / 10_000.0
    fee = cfg["backtest"]["fee_per_trade_usd"]
    cash = starting_equity  # realized equity; unrealized added for MTM
    peak, max_dd = starting_equity, 0.0
    position = None
    pending_stop = None  # stop from a signal awaiting next-bar entry
    trades = []
    closes = []
    days_in_market = 0
    warmup = cfg["strategy"]["slow_ma"]

    def close_position(fill_price, date, reason):
        nonlocal cash, position
        fill = fill_price * (1 - slip)
        pnl = (fill - position["entry"]) * position["qty"] - fee
        cash += pnl
        trades.append({**position, "exit": fill, "exit_date": date,
                       "pnl": pnl, "reason": reason,
                       "holding_days": position["holding_days"]})
        position = None

    for i, bar in enumerate(bars):
        closes.append(bar.close)

        # Fill yesterday's signal at today's open.
        if pending_stop is not None and position is None:
            entry = bar.open * (1 + slip)
            if entry > pending_stop:
                qty = position_size(cash, entry, pending_stop, cfg["risk"])
                if qty > 0:
                    risk_per_share = entry - pending_stop
                    position = {
                        "entry": entry, "entry_date": bar.date,
                        "entry_index": i, "qty": qty,
                        "stop": pending_stop,
                        "target": entry + cfg["strategy"]["take_profit_r"]
                        * risk_per_share,
                        "holding_days": 0,
                    }
                    cash -= fee
            pending_stop = None

        if position:
            position["holding_days"] = i - position["entry_index"]
            days_in_market += 1
            fast = sma(closes, cfg["strategy"]["fast_ma"])
            result = exit_fill(bar, position, fast,
                               position["holding_days"], cfg)
            if result:
                close_position(result[0], bar.date, result[1])

        if position is None and pending_stop is None and i >= warmup:
            sig = entry_signal(bars[: i + 1], cfg["strategy"])
            if sig.action == "enter_long":
                pending_stop = sig.stop_price

        mtm = cash
        if position:
            mtm += (bar.close - position["entry"]) * position["qty"]
        peak = max(peak, mtm)
        if peak > 0:
            max_dd = max(max_dd, (peak - mtm) / peak * 100.0)

    if position:  # liquidate so the open trade is not dropped
        position["holding_days"] = len(bars) - 1 - position["entry_index"]
        close_position(bars[-1].close, bars[-1].date, "end_of_data")

    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    eval_bars = max(1, len(bars) - warmup)
    return {
        "starting_equity": starting_equity,
        "ending_equity": round(cash, 2),
        "return_pct": round((cash / starting_equity - 1) * 100, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "trades": len(trades),
        "win_rate_pct": round(len(wins) / len(trades) * 100, 1) if trades else None,
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss else None,
        "avg_win_usd": round(gross_win / len(wins), 2) if wins else None,
        "avg_loss_usd": round(-gross_loss / len(losses), 2) if losses else None,
        "avg_holding_days": round(
            sum(t["holding_days"] for t in trades) / len(trades), 1
        ) if trades else None,
        "exposure_pct": round(days_in_market / eval_bars * 100, 1),
        "exit_reasons": {r: sum(1 for t in trades if t["reason"] == r)
                         for r in sorted({t["reason"] for t in trades})},
        "trade_log": trades,
    }


if __name__ == "__main__":
    with open(sys.argv[2]) as f:
        config = json.load(f)
    result = run(load_bars(sys.argv[1]), config)
    print(json.dumps(result, indent=2))
