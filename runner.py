#!/usr/bin/env python3
"""Daily runner for the US swing-trading agent (Alpaca PAPER only).

Modes:
  python3 runner.py --check           # verify keys + paper account, no orders
  python3 runner.py                   # dry run: print what it WOULD do
  python3 runner.py --execute-paper   # place paper orders (also requires
                                      # ALLOW_PAPER_ORDERS=true in env)

Run it once per trading day, ideally shortly before the US market opens
or during market hours. Signals use completed daily bars only.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent"))

from alpaca_paper import AlpacaError, AlpacaPaperClient
from risk import RiskHalt, check_can_trade, position_size
from strategy import Bar, entry_signal, sma

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(BASE_DIR, "state.json")
JOURNAL_PATH = os.path.join(BASE_DIR, "journal.jsonl")


def load_config():
    for name in ("config.json", "config.example.json"):
        path = os.path.join(BASE_DIR, name)
        if os.path.exists(path):
            with open(path) as f:
                return json.load(f)
    raise SystemExit("No config.json or config.example.json found.")


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH) as f:
            return json.load(f)
    return {"peak_equity": 0.0, "day_start": {}, "entries": {}}


def save_state(state):
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, indent=2)


def journal(event, **fields):
    record = {"ts": datetime.now(timezone.utc).isoformat(),
              "event": event, **fields}
    with open(JOURNAL_PATH, "a") as f:
        f.write(json.dumps(record) + "\n")


def to_bars(rows, drop_date=None):
    bars = []
    for r in rows:
        day = str(r["t"])[:10]
        if drop_date and day == drop_date:
            continue  # today's bar is still forming
        bars.append(Bar(day, float(r["o"]), float(r["h"]),
                        float(r["l"]), float(r["c"]), float(r.get("v") or 0)))
    return bars


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="verify paper account connection only")
    parser.add_argument("--execute-paper", action="store_true",
                        help="actually place PAPER orders (default: dry run)")
    args = parser.parse_args()

    cfg = load_config()
    if cfg.get("mode") != "paper":
        raise SystemExit('Config mode must be "paper". Live mode is not supported.')

    try:
        client = AlpacaPaperClient()
        account = client.account()
        clock = client.clock()
    except (RuntimeError, AlpacaError) as e:
        print(f"Connection failed: {e}")
        print("Check that ALPACA_API_KEY / ALPACA_SECRET_KEY are your PAPER "
              "keys (from the Paper Trading dashboard, not live).")
        return 1

    equity = float(account["equity"])
    print(f"Paper account: status={account.get('status')} "
          f"equity=${equity:,.2f} buying_power=${float(account['buying_power']):,.2f}")
    print(f"Market open: {clock.get('is_open')} "
          f"(next open {clock.get('next_open')}, next close {clock.get('next_close')})")
    if args.check:
        print("Connection OK. No orders placed.")
        return 0

    execute = args.execute_paper
    if execute and os.environ.get("ALLOW_PAPER_ORDERS") != "true":
        print("Refusing to execute: set ALLOW_PAPER_ORDERS=true as well. "
              "Two switches, on purpose.")
        return 1
    print("Mode:", "EXECUTE (paper orders)" if execute else "DRY RUN (no orders)")

    state = load_state()
    today = datetime.now(timezone.utc).date().isoformat()
    state["peak_equity"] = max(state.get("peak_equity", 0.0), equity)
    if state["day_start"].get("date") != today:
        state["day_start"] = {"date": today, "equity": equity}

    positions = {p["symbol"]: p for p in client.positions()}
    open_orders = client.open_orders()
    symbols_with_orders = {o["symbol"] for o in open_orders}

    try:
        check_can_trade(equity, state["peak_equity"],
                        state["day_start"]["equity"],
                        len(positions), cfg["risk"])
    except RiskHalt as e:
        print(f"RISK HALT: {e}. No new trades.")
        journal("risk_halt", reason=str(e), equity=equity)
        save_state(state)
        return 2

    universe = cfg["universe"]
    raw = client.daily_bars(universe)
    # Drop today's partial bar while the market is open.
    drop = str(clock.get("timestamp", ""))[:10] if clock.get("is_open") else None

    for symbol in universe:
        bars = to_bars(raw.get(symbol, []), drop_date=drop)
        if len(bars) < cfg["strategy"]["slow_ma"]:
            print(f"{symbol}: only {len(bars)} daily bars, skipping")
            continue
        closes = [b.close for b in bars]
        last = bars[-1]

        if symbol in positions:
            entry = state["entries"].get(symbol)
            pos = positions[symbol]
            print(f"{symbol}: holding {pos['qty']} sh, unrealized "
                  f"${float(pos['unrealized_pl']):,.2f} (last close {last.close:.2f} on {last.date})")
            if not entry:
                print(f"  No agent entry record; leaving it alone "
                      f"(bracket legs, if any, stay in charge).")
                continue
            held_days = sum(1 for b in bars if b.date > entry["entry_date"])
            fast = sma(closes, cfg["strategy"]["fast_ma"])
            trend_exit = (fast and last.close < fast
                          and last.close > entry["entry_price"])
            time_exit = held_days >= cfg["strategy"]["max_holding_days"]
            if trend_exit or time_exit:
                reason = "trend_exit" if trend_exit else "time_stop"
                print(f"  Exit signal ({reason}, held {held_days} trading days)")
                journal("exit_signal", symbol=symbol, reason=reason,
                        execute=execute)
                if execute:
                    for o in open_orders:
                        if o["symbol"] == symbol:
                            client.cancel_order(o["id"])
                    client.close_position(symbol)
                    del state["entries"][symbol]
                    journal("exit_submitted", symbol=symbol, reason=reason)
            continue

        if symbol in symbols_with_orders:
            print(f"{symbol}: open order already exists, skipping")
            continue

        sig = entry_signal(bars, cfg["strategy"])
        if sig.action != "enter_long":
            print(f"{symbol}: no entry ({sig.reason}); last close "
                  f"{last.close:.2f} on {last.date}")
            continue

        entry_price = last.close
        stop = round(sig.stop_price, 2)
        target = round(entry_price + cfg["strategy"]["take_profit_r"]
                       * (entry_price - stop), 2)
        qty = position_size(equity, entry_price, stop, cfg["risk"])
        if qty <= 0:
            print(f"{symbol}: signal but position size rounds to 0, skipping")
            continue
        print(f"{symbol}: ENTRY signal ({sig.reason}) qty={qty} "
              f"~${entry_price:.2f} stop=${stop:.2f} target=${target:.2f}")
        journal("entry_signal", symbol=symbol, qty=qty,
                entry_ref=entry_price, stop=stop, target=target,
                execute=execute)
        if execute:
            order = client.submit_bracket_buy(
                symbol, qty, stop, target,
                client_order_id=f"swing-{symbol}-{today}")
            state["entries"][symbol] = {
                "entry_date": today, "entry_price": entry_price,
                "stop": stop, "target": target, "qty": qty,
                "order_id": order.get("id"),
            }
            journal("entry_submitted", symbol=symbol, qty=qty,
                    order_id=order.get("id"))

    save_state(state)
    print("Done. Journal:", JOURNAL_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
