# US Swing Trading Agent (Paper-First)

A risk-first swing-trading agent for US stocks/ETFs, built for Bhanupraveen.
**Status: v1 with local runner. Paper trading only. No live orders.**
To run it on your own computer, follow `SETUP_LOCAL.md`.

## Honest expectations

No strategy wins on every kind of trade, and no backtest guarantees future
results. This agent is designed to (1) only trade one defined setup,
(2) size positions so a single loss is small, and (3) stop itself when
loss limits are hit. Capital preservation comes before profit.

## Strategy v1: trend + pullback (long only)

A symbol is a candidate only when all of these hold on daily bars:

- Price is above its 200-day moving average (long-term uptrend)
- 50-day average is above the 200-day average (trend alignment)
- RSI(14) is between 40 and 60 (a pullback, not chasing a spike)
- Price is above its 20-day average again (pullback ending)

Exits:

- Stop-loss at entry minus 2 x ATR(14)
- Take-profit / trailing exit when price closes below the 20-day average
  after being in profit, or at +3R, whichever comes first
- Hard time stop after 30 trading days

## Risk rules (enforced in code, not by willpower)

- Paper endpoint only; live base URL is rejected by the client
- Long only. No leverage, no shorting, no options
- Max risk per trade: 0.5% of account equity
- Max position size: 10% of account equity
- Max open positions: 5
- Daily loss limit: 1% of equity -> no new trades that day
- Drawdown kill switch: 5% from peak equity -> agent halts entirely
- Orders are disabled unless `ALLOW_PAPER_ORDERS=true` is set explicitly

## Layout

- `agent/strategy.py` - indicators and entry/exit signals
- `agent/risk.py` - position sizing and kill-switch checks
- `agent/backtest.py` - CSV-based backtester with fees and slippage
- `agent/alpaca_paper.py` - Alpaca paper API client (paper URL enforced)
- `runner.py` - daily runner: `--check`, dry run, `--execute-paper`
- `SETUP_LOCAL.md` - step-by-step setup for your own computer
- `BACKTEST.md` - 11-year backtest report and verdict
- `config.example.json` - all tunable limits in one place
- `tests/` - unit tests for risk and strategy logic

## Roadmap

1. [x] v1 code + tests
2. [x] Backtest on historical daily data (fees + slippage included) — see `BACKTEST.md`
3. [ ] Run locally against Alpaca paper account (keys in local env vars, never chat)
4. [ ] Paper-trade for at least 4-8 weeks; review journal weekly
5. [ ] Only then discuss live trading: eligibility, funding, tax, and
       explicit approval, starting far smaller than the paper account

## Running tests

```bash
cd us-swing-trading-agent
python3 -m unittest discover -s tests -v
```
