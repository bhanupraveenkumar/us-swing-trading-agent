# Backtest Report — US Swing Trading Agent v1

Run date: 2026-12-16. **Paper/research only. No orders were placed, no API
keys were used, and nothing here promises or predicts future returns.**

## Verdict (read this first)

The strategy made money on all four ETFs over ~11 years, with small
drawdowns — but the returns are tiny (0.2–0.7% per year on the account)
because the risk rules only ever deploy a small slice of capital, and it
**badly underperformed simply buying and holding**, even compared with a
buy-and-hold position capped at the same 10% maximum allocation. The
per-trade expectancy is positive in-sample (profit factor 1.24–1.77), which
is enough to justify paper trading it as a learning and risk-system test.
It is **not** evidence of an edge strong enough to trade live money, and in
its current sizing it is not an income system. QQQ was the strongest symbol;
DIA and IWM results largely evaporate under harsher cost assumptions.

## Data

- Source: Yahoo Finance daily OHLCV via the open-source `yfinance` Python
  package (v1.8.0), downloaded 2026-12-16. `yfinance` is unofficial and not
  affiliated with Yahoo; data is for personal/research use and can change
  or be rate-limited. Raw CSVs are saved in `data/` for reproducibility.
- Symbols (config universe): SPY, QQQ, DIA, IWM.
- Range downloaded: 2015-01-02 to 2026-12-15, 3,006 daily bars per symbol,
  no missing rows or invalid OHLC bars found.
- Adjustment: `auto_adjust=True`, so OHLC prices are adjusted for both
  splits and dividends (total-return-style prices). See
  [yfinance Close vs Adjusted Close](https://howwise.online/q/yfinance-close-vs-adjusted-close-get-raw-prices).
- Warmup: the first 200 bars feed the 200-day moving average; trading and
  the buy-and-hold comparison start 2015-10-19, giving an evaluation
  window of 2,806 bars (~11.1 years).
- A connected market-data connector (Financial Datasets) was checked first
  but is not connected on this account, so it was not used.

## Methodology

- Strategy and risk rules exactly as in `README.md` / `config.example.json`:
  trend + pullback entry (price > 200DMA, 50DMA > 200DMA, RSI 40–60,
  price > 20DMA), long only, stop at entry − 2×ATR, +3R target, trend exit
  below 20DMA in profit, 30-day time stop.
- Each symbol was backtested **standalone** with $100,000 starting equity.
  The backtester models **one position at a time per symbol**; it does not
  model a combined multi-symbol portfolio, correlated positions, or the
  5-position account limit across symbols. Averaging the four standalone
  returns (+4.54% total) approximates an equal capital split, nothing more.
- Position sizing: risk 0.5% of equity per trade, capped at 10% of equity
  per position. The remaining ~90%+ of the account sits in cash earning 0%
  in this model (no T-bill/interest credit).
- Costs: 5 bps slippage on entry and on exit (10 bps round trip), $0 fees,
  per config.
- Execution model (bugs found and fixed before trusting the numbers):
  1. Entries previously filled at the same close that generated the signal
     (lookahead). Now signals fill at the **next bar's open**.
  2. Drawdown previously ignored unrealized losses. Equity is now marked
     to market daily.
  3. Stop fills previously assumed the exact stop price even on gaps. A gap
     through the stop now fills at the open.
  4. A position open at the end of data was previously dropped. It is now
     liquidated at the last close and counted.
  5. If stop and target are both touched in one daily bar, the stop is
     assumed to fill first (conservative; intrabar order is unknowable).
- Unit tests after the fixes: 11 passing (`python3 -m unittest discover -s tests`).

## Results

### Strategy (standalone per symbol, $100k start)

| Symbol | Return | CAGR | Max drawdown | Trades | Win rate | Profit factor | Avg hold | Time in market |
|---|---|---|---|---|---|---|---|---|
| SPY | +3.60% | +0.32%/yr | 1.85% | 98 | 52.0% | 1.34 | 14.2d | 53.0% |
| QQQ | +8.60% | +0.74%/yr | 1.98% | 93 | 62.4% | 1.77 | 14.5d | 51.5% |
| DIA | +2.39% | +0.21%/yr | 2.21% | 95 | 56.8% | 1.24 | 14.5d | 52.4% |
| IWM | +3.58% | +0.32%/yr | 4.35% | 80 | 58.8% | 1.33 | 13.8d | 42.3% |

Exit mix was dominated by stop-losses (31–45 per symbol) and trend exits
(30–38); only 8–12 trades per symbol reached the +3R target. Average win
($226–$341) was only slightly larger than average loss ($224–$332), so the
positive expectancy leans heavily on win rate, not on big winners.

### Buy-and-hold over the same evaluation window (2015-10-19 → 2026-12-15)

| Symbol | B&H return (100% invested) | B&H CAGR | B&H max drawdown | B&H return at 10% allocation* |
|---|---|---|---|---|
| SPY | +305.0% | +13.38%/yr | 33.7% | +30.5% |
| QQQ | +523.5% | +17.86%/yr | 35.1% | +52.3% |
| DIA | +245.1% | +11.77%/yr | 36.7% | +24.5% |
| IWM | +156.4% | +8.82%/yr | 41.1% | +15.6% |

\* 10% in the ETF, 90% idle cash — the same maximum capital the strategy is
allowed to deploy in one symbol, held passively. Even on that like-for-like
basis, buy-and-hold returned roughly **4–10× more** than the strategy on
every symbol, with portfolio-level drawdowns (~3.4–4.1%) only modestly
worse than the strategy's. This was a historically strong bull-market
window, which flatters buy-and-hold — but that is precisely the opportunity
cost a real account would have paid.

### Robustness checks

Sub-period P&L by entry date (strategy, standalone):

| Symbol | 2015–2020 | 2021–2026 |
|---|---|---|
| SPY | +$1,519 (45 trades, 53.3% wins) | +$2,085 (53 trades, 50.9% wins) |
| QQQ | +$4,918 (43 trades, 65.1% wins) | +$3,683 (50 trades, 60.0% wins) |
| DIA | +$1,363 (42 trades, 50.0% wins) | +$1,022 (53 trades, 62.3% wins) |
| IWM | +$4,636 (36 trades, 63.9% wins) | **−$1,052** (44 trades, 54.5% wins) |

Harsher costs (20 bps slippage each way + $1 fee per side):

| Symbol | Return | Profit factor |
|---|---|---|
| SPY | +0.82% | 1.08 |
| QQQ | +6.04% | 1.50 |
| DIA | −0.05% | 1.00 |
| IWM | +0.96% | 1.09 |

QQQ survives harsher costs; the other three are close to break-even, which
means their apparent edge is within the margin of cost assumptions.

## Limitations

- **One position at a time, per symbol, standalone accounts.** No portfolio
  effects, correlation, or shared cash. Real combined behaviour will differ.
- **Capital mostly idle.** Returns are diluted by the 10% position cap and
  ~50% time in market. Scaling size up would scale drawdowns too; this
  backtest does not prove the strategy deserves bigger size.
- **Bull-market window.** 2015–2026 contains the COVID crash and the 2022
  bear market, but no prolonged sideways/bear regime. Trend-following looks
  best exactly in periods like this.
- **Selection / survivorship bias.** The universe is four large, surviving,
  liquid ETFs chosen today. That avoids delisted-stock survivorship problems
  but still embeds hindsight in symbol choice.
- **Overfitting risk.** Parameters (20/50/200DMA, RSI 40–60, 2×ATR, 3R) are
  conventional values and were not optimized on this data in this run, which
  helps — but any parameter set that "looks reasonable" after seeing market
  history carries some implicit fitting. No walk-forward/out-of-sample test
  has been done yet.
- **Dividends.** Adjusted prices embed dividend reinvestment in both the
  strategy and buy-and-hold numbers. Alpaca paper trading does not simulate
  dividends, so paper results will not match this backtest exactly.
- **Costs are assumptions.** 5 bps slippage and $0 fees are optimistic for
  small accounts once spreads, FX conversion, wire fees, and taxes (for an
  India-resident investor: LRS/TCS, US dividend withholding, Indian capital
  gains) are counted. None of those are modelled.
- **Daily-bar granularity.** Intrabar stop/target ordering, partial fills,
  halts, and overnight gap risk beyond the open are approximated.
- **Data quality.** Free Yahoo data via an unofficial library; adjusted
  history is rewritten as new dividends occur, so re-running later will not
  reproduce these numbers to the cent.

## Recommendation

1. **Paper-trade it** — the positive in-sample expectancy and disciplined
   risk behaviour justify testing the plumbing, journaling, and the user's
   own reaction to drawdowns with fake money for 4–8 weeks.
2. **Do not trade it live** on this evidence. It underperforms a passive
   10% allocation by a wide margin in-sample, and three of four symbols are
   cost-fragile.
3. Before any live discussion: build a true multi-symbol portfolio
   backtest, add walk-forward validation, model cash yield, taxes and FX,
   and decide honestly whether the goal is trading returns or simply owning
   diversified ETFs — over this window, owning won easily.
