"""True multi-symbol portfolio backtester (v2 exploration, research only).

One shared account trading several symbols at once, using exactly the v1
entry/exit rules and execution model from backtest.py:

- Signals computed on a bar's close, filled at the NEXT bar's open.
- Gap through the stop fills at the open; stop assumed before target
  when both are touched in one bar.
- Equity marked to market daily (drawdown includes unrealized losses).
- Positions still open at the end are liquidated at the last close.
- Slippage (bps per side) and flat fee per side from config.

Portfolio-specific rules:

- Single cash balance shared across symbols; a fill can never spend
  cash the account does not have (no leverage, no margin).
- At most one open position per symbol, and at most
  risk.max_open_positions positions in total.
- Position sizing uses marked-to-market account equity at the moment
  of the fill (cash + open positions valued at today's opens), then
  the v1 risk-budget and position-cap limits, then available cash.
  In the v1 standalone backtest the sizing base was realized cash,
  which equals equity there because entries only happen when flat;
  a single-symbol portfolio run therefore reproduces v1 exactly.
- Same-morning fills are processed in universe order, so when cash is
  the binding constraint earlier symbols fill first. That ordering is
  arbitrary and is reported, not hidden.

Not modelled (same omissions as v1, flagged in V2_EXPLORATION.md):
the daily-loss limit and drawdown kill switch are NOT enforced during
the run; instead the result reports whether/when they would have
triggered on the marked-to-market equity curve. Cash earns 0%.
"""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backtest import exit_fill, load_bars  # noqa: E402
from risk import position_size  # noqa: E402
from strategy import entry_signal, sma  # noqa: E402


def precompute_signals(bars_by_symbol, cfg):
    """Entry stop price per symbol per bar index, or None.

    Signals depend only on a symbol's own bars, so they are computed
    once and reused across sizing variants -- every variant sees the
    identical signal set, only sizing/cash interactions differ.
    """
    warmup = cfg["strategy"]["slow_ma"]
    signals = {}
    for symbol, bars in bars_by_symbol.items():
        stops = [None] * len(bars)
        for i in range(warmup, len(bars)):
            sig = entry_signal(bars[: i + 1], cfg["strategy"])
            if sig.action == "enter_long":
                stops[i] = sig.stop_price
        signals[symbol] = stops
    return signals


def _cagr_pct(start, end, eval_bars):
    years = eval_bars / 252.0
    if start <= 0 or end <= 0 or years <= 0:
        return None
    return round(((end / start) ** (1.0 / years) - 1.0) * 100.0, 2)


def _max_dd_pct(equities):
    peak, max_dd = None, 0.0
    for equity in equities:
        peak = equity if peak is None else max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak * 100.0)
    return round(max_dd, 2)


def run_portfolio(bars_by_symbol, cfg, starting_equity=100_000.0,
                  signals=None):
    symbols = list(bars_by_symbol)
    lengths = {len(bars_by_symbol[s]) for s in symbols}
    if len(lengths) != 1:
        raise ValueError("all symbols must have the same number of bars")
    n_bars = lengths.pop()
    dates = [b.date for b in bars_by_symbol[symbols[0]]]
    for symbol in symbols[1:]:
        if [b.date for b in bars_by_symbol[symbol]] != dates:
            raise ValueError(f"bar dates for {symbol} do not align")
    if signals is None:
        signals = precompute_signals(bars_by_symbol, cfg)

    slip = cfg["backtest"]["slippage_bps"] / 10_000.0
    fee = cfg["backtest"]["fee_per_trade_usd"]
    risk_cfg = cfg["risk"]
    max_positions = risk_cfg["max_open_positions"]
    warmup = cfg["strategy"]["slow_ma"]
    closes = {s: [b.close for b in bars_by_symbol[s]] for s in symbols}

    cash = starting_equity
    positions = {}   # symbol -> position dict
    pending = {}     # symbol -> stop price awaiting next-bar fill
    trades = []
    equity_curve = []  # (date, marked-to-market equity at close)
    sizing = {"cap_bound": 0, "risk_bound": 0, "cash_bound": 0,
              "blocked_no_cash": 0, "blocked_max_positions": 0,
              "skipped_entry_at_or_below_stop": 0}
    position_count_days = {}
    gross_exposure_pcts = []
    eval_bars = max(1, n_bars - warmup)

    def equity_at_open(i):
        return cash + sum(
            pos["qty"] * bars_by_symbol[s][i].open
            for s, pos in positions.items())

    for i in range(n_bars):
        # 1. Fill yesterday's signals at today's open, universe order.
        for symbol in symbols:
            if symbol not in pending or symbol in positions:
                continue
            stop = pending.pop(symbol)
            if len(positions) >= max_positions:
                sizing["blocked_max_positions"] += 1
                continue
            bar = bars_by_symbol[symbol][i]
            entry = bar.open * (1 + slip)
            if entry <= stop:
                sizing["skipped_entry_at_or_below_stop"] += 1
                continue
            equity = equity_at_open(i)
            qty = position_size(equity, entry, stop, risk_cfg)
            by_risk = int(equity * risk_cfg["max_risk_per_trade_pct"]
                          / 100.0 // (entry - stop))
            by_value = int(equity * risk_cfg["max_position_pct"]
                           / 100.0 // entry)
            by_cash = int((cash - fee) // entry) if cash > fee else 0
            if by_cash < qty:
                sizing["cash_bound"] += 1
                qty = by_cash
            elif by_value <= by_risk:
                sizing["cap_bound"] += 1
            else:
                sizing["risk_bound"] += 1
            if qty <= 0:
                sizing["blocked_no_cash"] += 1
                continue
            cash -= qty * entry + fee
            positions[symbol] = {
                "symbol": symbol, "entry": entry, "entry_date": bar.date,
                "entry_index": i, "qty": qty, "stop": stop,
                "target": entry + cfg["strategy"]["take_profit_r"]
                * (entry - stop),
                "holding_days": 0,
            }

        # 2. Exits on today's bar (including positions entered today,
        #    exactly as in v1).
        for symbol in list(positions):
            pos = positions[symbol]
            bar = bars_by_symbol[symbol][i]
            pos["holding_days"] = i - pos["entry_index"]
            fast = sma(closes[symbol][: i + 1],
                       cfg["strategy"]["fast_ma"])
            result = exit_fill(bar, pos, fast, pos["holding_days"], cfg)
            if result:
                fill = result[0] * (1 - slip)
                cash += pos["qty"] * fill - fee
                trades.append({
                    **pos, "exit": fill, "exit_date": bar.date,
                    "pnl": (fill - pos["entry"]) * pos["qty"] - 2 * fee,
                    "reason": result[1],
                })
                del positions[symbol]

        # 3. New signals at today's close for flat symbols. A symbol
        #    that exited today may signal again today (v1 behaviour).
        if i >= warmup:
            for symbol in symbols:
                if symbol in positions or symbol in pending:
                    continue
                if len(positions) + len(pending) >= max_positions:
                    break
                stop = signals[symbol][i]
                if stop is not None:
                    pending[symbol] = stop

        # 4. Mark to market at the close.
        gross = sum(pos["qty"] * closes[s][i]
                    for s, pos in positions.items())
        equity = cash + gross
        equity_curve.append((dates[i], equity))
        if i >= warmup:
            count = len(positions)
            position_count_days[count] = \
                position_count_days.get(count, 0) + 1
            if equity > 0:
                gross_exposure_pcts.append(gross / equity * 100.0)

    # Liquidate anything still open so no trade is silently dropped.
    for symbol in list(positions):
        pos = positions[symbol]
        pos["holding_days"] = n_bars - 1 - pos["entry_index"]
        fill = closes[symbol][-1] * (1 - slip)
        cash += pos["qty"] * fill - fee
        trades.append({
            **pos, "exit": fill, "exit_date": dates[-1],
            "pnl": (fill - pos["entry"]) * pos["qty"] - 2 * fee,
            "reason": "end_of_data",
        })
        del positions[symbol]

    trades.sort(key=lambda t: (t["entry_date"], t["symbol"]))
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    equities = [e for _, e in equity_curve]

    # Diagnostics for the risk rules v1's backtest never enforced.
    peak, first_kill_date = starting_equity, None
    for date, equity in equity_curve:
        peak = max(peak, equity)
        if (first_kill_date is None and peak > 0 and
                (peak - equity) / peak * 100.0
                >= risk_cfg["drawdown_kill_switch_pct"]):
            first_kill_date = date
    daily_returns = [
        (equity_curve[i][1] / equity_curve[i - 1][1] - 1.0) * 100.0
        for i in range(max(1, warmup), n_bars)
        if equity_curve[i - 1][1] > 0
    ]
    daily_limit_days = sum(
        1 for r in daily_returns
        if r <= -risk_cfg["daily_loss_limit_pct"])

    per_symbol = {}
    for symbol in symbols:
        own = [t for t in trades if t["symbol"] == symbol]
        own_wins = [t for t in own if t["pnl"] > 0]
        per_symbol[symbol] = {
            "trades": len(own),
            "pnl": round(sum(t["pnl"] for t in own), 2),
            "win_rate_pct": round(len(own_wins) / len(own) * 100, 1)
            if own else None,
        }

    return {
        "symbols": symbols,
        "starting_equity": starting_equity,
        "ending_equity": round(cash, 2),
        "return_pct": round((cash / starting_equity - 1) * 100, 2),
        "cagr_pct": _cagr_pct(starting_equity, cash, eval_bars),
        "max_drawdown_pct": _max_dd_pct(equities),
        "trades": len(trades),
        "win_rate_pct": round(len(wins) / len(trades) * 100, 1)
        if trades else None,
        "profit_factor": round(gross_win / gross_loss, 2)
        if gross_loss else None,
        "avg_win_usd": round(gross_win / len(wins), 2) if wins else None,
        "avg_loss_usd": round(-gross_loss / len(losses), 2)
        if losses else None,
        "avg_holding_days": round(
            sum(t["holding_days"] for t in trades) / len(trades), 1)
        if trades else None,
        "exit_reasons": {r: sum(1 for t in trades if t["reason"] == r)
                         for r in sorted({t["reason"] for t in trades})},
        "per_symbol": per_symbol,
        "sizing_binding": sizing,
        "position_count_days": {str(k): position_count_days[k]
                                for k in sorted(position_count_days)},
        "max_concurrent_positions": max(position_count_days, default=0),
        "avg_gross_exposure_pct": round(
            sum(gross_exposure_pcts) / len(gross_exposure_pcts), 1)
        if gross_exposure_pcts else None,
        "max_gross_exposure_pct": round(max(gross_exposure_pcts), 1)
        if gross_exposure_pcts else None,
        "pct_days_any_position": round(
            sum(v for k, v in position_count_days.items() if k > 0)
            / eval_bars * 100, 1),
        "risk_rule_diagnostics": {
            "kill_switch_pct": risk_cfg["drawdown_kill_switch_pct"],
            "first_kill_switch_date": first_kill_date,
            "daily_loss_limit_pct": risk_cfg["daily_loss_limit_pct"],
            "days_close_to_close_at_or_beyond_daily_limit":
                daily_limit_days,
            "worst_day_close_to_close_pct": round(min(daily_returns), 2)
            if daily_returns else None,
        },
        "equity_curve": equity_curve,
        "trade_log": trades,
    }


def benchmark(bars_by_symbol, weights, cfg, starting_equity=100_000.0):
    """Buy-and-hold from the evaluation start close, no rebalancing,
    no costs, uninvested weight in cash earning 0% (as in v1)."""
    warmup = cfg["strategy"]["slow_ma"]
    symbols = list(weights)
    n_bars = len(bars_by_symbol[symbols[0]])
    start_closes = {s: bars_by_symbol[s][warmup].close for s in symbols}
    cash_weight = 1.0 - sum(weights.values())
    equities = []
    for i in range(warmup, n_bars):
        value = cash_weight + sum(
            weights[s] * bars_by_symbol[s][i].close / start_closes[s]
            for s in symbols)
        equities.append(starting_equity * value)
    eval_bars = max(1, n_bars - warmup)
    return {
        "weights": weights,
        "cash_weight": round(cash_weight, 4),
        "starting_equity": starting_equity,
        "ending_equity": round(equities[-1], 2),
        "return_pct": round((equities[-1] / starting_equity - 1) * 100, 2),
        "cagr_pct": _cagr_pct(starting_equity, equities[-1], eval_bars),
        "max_drawdown_pct": _max_dd_pct(equities),
        "start_date": bars_by_symbol[symbols[0]][warmup].date,
        "end_date": bars_by_symbol[symbols[0]][-1].date,
    }


def subperiods(result, split_date="2020-12-31"):
    """Split a portfolio result at split_date two ways: trade P&L by
    entry date, and equity-curve return/drawdown within each period."""
    trades = result["trade_log"]
    by_entry = {}
    for label, own in (
            (f"entry<={split_date}",
             [t for t in trades if t["entry_date"] <= split_date]),
            (f"entry>{split_date}",
             [t for t in trades if t["entry_date"] > split_date])):
        wins = [t for t in own if t["pnl"] > 0]
        gross_win = sum(t["pnl"] for t in wins)
        gross_loss = abs(sum(t["pnl"] for t in own if t["pnl"] <= 0))
        by_entry[label] = {
            "trades": len(own),
            "pnl": round(sum(t["pnl"] for t in own), 2),
            "win_rate_pct": round(len(wins) / len(own) * 100, 1)
            if own else None,
            "profit_factor": round(gross_win / gross_loss, 2)
            if gross_loss else None,
        }
    curve = result["equity_curve"]
    first = [e for d, e in curve if d <= split_date]
    second = [e for d, e in curve if d > split_date]
    equity_split = {
        "split_date": split_date,
        "equity_at_split": round(first[-1], 2) if first else None,
        "first_period_return_pct": round(
            (first[-1] / result["starting_equity"] - 1) * 100, 2)
        if first else None,
        "first_period_max_dd_pct": _max_dd_pct(
            [result["starting_equity"]] + first) if first else None,
        "second_period_return_pct": round(
            (result["ending_equity"] / first[-1] - 1) * 100, 2)
        if first else None,
        "second_period_max_dd_pct": _max_dd_pct(
            [first[-1]] + second) if first and second else None,
    }
    return {"by_entry_date": by_entry, "by_equity_curve": equity_split}


def variant_cfg(cfg, cap_pct, risk_pct):
    out = copy.deepcopy(cfg)
    out["risk"]["max_position_pct"] = cap_pct
    out["risk"]["max_risk_per_trade_pct"] = risk_pct
    return out


def _strip(result):
    return {k: v for k, v in result.items()
            if k not in ("equity_curve", "trade_log")}


def run_all(data_dir, cfg):
    universe = cfg["universe"]
    bars = {s: load_bars(os.path.join(data_dir, f"{s}.csv"))
            for s in universe}
    signals = precompute_signals(bars, cfg)
    grid = {}
    base = None
    for cap in (10.0, 20.0, 30.0):
        for risk in (0.5, 1.0):
            result = run_portfolio(bars, variant_cfg(cfg, cap, risk),
                                   signals=signals)
            grid[f"cap{cap:g}_risk{risk:g}"] = _strip(result)
            if cap == 10.0 and risk == 0.5:
                base = result
    qqq_bars = {"QQQ": bars["QQQ"]}
    qqq_only = run_portfolio(qqq_bars, cfg,
                             signals={"QQQ": signals["QQQ"]})
    return {
        "eval_start": bars[universe[0]][cfg["strategy"]["slow_ma"]].date,
        "eval_end": bars[universe[0]][-1].date,
        "eval_bars": len(bars[universe[0]]) - cfg["strategy"]["slow_ma"],
        "base_cap10_risk0.5_subperiods": subperiods(base),
        "grid": grid,
        "qqq_only_cap10_risk0.5": _strip(qqq_only),
        "benchmarks": {
            "40pct_spy_60pct_cash": benchmark(bars, {"SPY": 0.4}, cfg),
            "10pct_each_etf_60pct_cash": benchmark(
                bars, {s: 0.1 for s in universe}, cfg),
        },
    }


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    with open(os.path.join(root, "config.example.json")) as f:
        config = json.load(f)
    output = run_all(os.path.join(root, "data"), config)
    out_path = os.path.join(root, "data", "v2_results.json")
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2)
    print(json.dumps(output, indent=2))
    print(f"# wrote {out_path}", file=sys.stderr)
