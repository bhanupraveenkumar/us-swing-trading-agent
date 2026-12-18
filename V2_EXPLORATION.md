# V2 Exploration — Portfolio Backtest & Sizing Sensitivity

Run date: 2026-12-16. **Paper/research only. No orders were placed, no API
keys were used, and nothing here promises or predicts future returns.**
This builds on `BACKTEST.md` (v1 standalone-per-symbol results) and reuses
the same saved CSVs in `data/` — no data was re-downloaded.

## Verdict (read this first)

**Paper-trade v1 as-is. Do not adopt a larger sizing variant.**

- In one shared $100k account, v1's exact rules (10% position cap, 0.5%
  risk per trade, SPY/QQQ/DIA/IWM together) returned **+19.0% over
  ~11.1 years (1.57%/yr CAGR) with a 5.14% max drawdown** — much more
  than the +4.54% average of the v1 standalone runs, because a real
  account can hold up to four 10% positions at once. But it still badly
  trails passive benchmarks at similar capital deployment: 40% SPY /
  60% cash returned **+122.0%** and 10% in each ETF / 60% cash returned
  **+123.0%** over the same window (with larger ~18–19% drawdowns).
- Bigger sizing does not improve the strategy; it only scales it. Every
  sizing variant takes the **identical 366 trades** with the same 57.4%
  win rate and near-identical profit factor (1.39–1.43). The most
  aggressive cell tested (30% cap, 1% risk) returned +54.2% but with a
  12.4% drawdown — and it would have tripped the agent's own 5%
  drawdown kill switch on 2015-12-31, i.e. the agent as coded would
  have halted almost immediately and never earned the rest.
- The edge weakened in the second half of the sample (profit factor
  1.75 for trades entered 2015–2020 vs 1.22 for 2021–2026), which is
  another reason not to size up on this evidence.
- QQQ-only looks best per unit of drawdown, but picking QQQ *because*
  it won in-sample is selection bias, not evidence. Keep the
  four-symbol universe for the paper test.

## Methodology

- **Data:** the existing `data/{SPY,QQQ,DIA,IWM}.csv` files (Yahoo
  Finance via `yfinance`, dividend/split-adjusted, 2015-01-02 to
  2026-12-15; see `BACKTEST.md`). All four symbols share identical
  trading dates. First 200 bars are warmup; evaluation window is
  2015-10-19 to 2026-12-15 (2,806 bars, ~11.1 years at 252 bars/yr).
- **Portfolio model** (new code: `agent/portfolio_backtest.py`): one
  $100,000 account, shared cash, at most one position per symbol and
  at most 5 positions total (so at most 4 in practice), long only, no
  leverage — a fill can never spend cash the account does not have.
- **Rules identical to v1:** trend + pullback entry (price > 200DMA,
  50DMA > 200DMA, RSI 40–60, price > 20DMA); stop at signal close
  − 2×ATR; +3R target; trend exit below 20DMA in profit; 30-day time
  stop. Signals fill at the **next bar's open**; a gap through the
  stop fills at the open; stop is assumed before target within a bar;
  equity is **marked to market daily**; positions open at the end are
  liquidated at the last close. Costs: **5 bps slippage per side**,
  $0 fees, cash earns 0% — all as in v1.
- **Sizing:** v1's `position_size` (risk budget and position cap),
  applied to marked-to-market account equity at the moment of the
  fill, then limited by available cash. Same-morning fills process in
  universe order (SPY, QQQ, DIA, IWM), which only matters when cash
  binds (see sensitivity). In v1 standalone runs the sizing base was
  realized cash, which equals equity there because entries only happen
  when flat.
- **Validation:** a QQQ-only portfolio run reproduces the v1
  standalone QQQ result **exactly** (+8.60%, 1.98% max drawdown, 93
  trades, $108,600.41 ending equity), and the four-symbol base run
  takes exactly the union of the standalone trades (366 = 98+93+95+80,
  same per-symbol win rates and exit mix). The only differences from
  v1 are shared cash/equity and concurrent positions.
- **Not enforced, but measured:** like the v1 backtest, this run does
  **not** enforce the 1% daily-loss limit or 5% drawdown kill switch
  during the simulation. Instead it reports whether/when they would
  have triggered on the marked-to-market equity curve (daily loss
  approximated close-to-close; intraday values could differ). This
  matters — see below.
- **Benchmarks:** buy-and-hold from the 2015-10-19 close, no
  rebalancing, no costs, uninvested share in cash earning 0% (same
  conventions as v1's buy-and-hold). Both benchmarks deploy 40%
  initially — the same maximum the base strategy can deploy (4 × 10%).

## 1. Base portfolio vs v1 standalone vs benchmarks

| Run | Return | CAGR | Max drawdown | Trades | Win rate | Profit factor |
|---|---|---|---|---|---|---|
| **Portfolio base (cap 10%, risk 0.5%)** | **+19.0%** | **+1.57%/yr** | **5.14%** | 366 | 57.4% | 1.42 |
| v1 standalone, average of 4 symbols* | +4.54% | ~+0.40%/yr | 1.85–4.35% each | 80–98 each | 52.0–62.4% | 1.24–1.77 |
| Benchmark: 40% SPY / 60% cash | +122.0% | +7.42%/yr | 18.44% | — | — | — |
| Benchmark: 10% each ETF / 60% cash | +123.0% | +7.47%/yr | 18.92% | — | — | — |

\* Each standalone run had its own $100k and could deploy at most 10%
of it, so averaging them understates what one account following the
config would do. The portfolio's dollar profit ($18,998) is close to
the sum of the four standalone profits ($18,174); the small excess is
compounding — positions are sized off a faster-growing equity base.

What the portfolio actually looked like day to day:

- Average gross exposure was only **18.4%** of equity (max 41.0%),
  despite a 40% theoretical maximum. The account held at least one
  position on 69.7% of evaluation days, averaged 1.86 open positions,
  and held 3–4 positions on 40.9% of days. Most capital still sat idle.
- Per-symbol contribution: QQQ +$8,764 (46% of all profit), SPY
  +$3,808, IWM +$3,773, DIA +$2,654. Exit mix: 151 stops, 137 trend
  exits, 41 time stops, 37 targets. Average win $308 vs average loss
  −$293, average hold 14.3 days — expectancy still leans on win rate,
  not big winners.
- **Correlation is the hidden cost v1 couldn't show.** Standalone
  drawdowns were 1.85–4.35%; combined, the account drew down **5.14%**
  (peak 2021-11-19 → trough 2023-03-09), because the four ETFs tend to
  signal, and stop out, together. That **breaches the agent's own 5%
  drawdown kill switch** (first reached 2023-03-09). The 1% daily-loss
  limit would have been hit on 1 day close-to-close (worst day
  −1.39%, 2020-02-24). Neither rule was enforced in this simulation, so
  a live agent following the README would have halted in March 2023
  unless a restart procedure existed.
- Even adjusting crudely for drawdown, the strategy trails passive:
  total return per unit of max drawdown is ~3.7 for the base portfolio
  vs ~6.5–6.6 for the benchmarks. This was a strong bull-market
  window, which flatters buy-and-hold — but that is the opportunity
  cost a real account would have paid. (Omitting cash yield hurts the
  strategy more than the benchmarks, since it holds more cash on
  average; T-bill interest would narrow, not close, a gap this size.)

## 2. Sensitivity: position cap × risk per trade (pre-declared grid)

Only the position cap and risk-per-trade were varied — 10%/20%/30% cap
with 0.5%/1.0% risk, six combinations, everything else identical,
same signal set. **This is in-sample sensitivity, not optimization and
not proof.** The best-looking cell was not known in advance; choosing
it after seeing these numbers would be fitting size to this particular
history. Bigger size scales drawdown along with return, and the
kill-switch/daily-loss diagnostics show the larger cells are
incompatible with the agent's current risk limits.

| Cap | Risk | Return | CAGR | Max DD | Trades | Win rate | Profit factor | Avg / max exposure |
|---|---|---|---|---|---|---|---|---|
| **10%** | **0.5% (v1)** | **+19.0%** | **+1.57%** | **5.14%** | 366 | 57.4% | 1.42 | 18.4% / 41.0% |
| 10% | 1.0% | +19.3% | +1.60% | 5.13% | 366 | 57.4% | 1.42 | 18.6% / 41.4% |
| 20% | 0.5% | +34.2% | +2.68% | 6.83% | 366 | 57.4% | 1.43 | 30.6% / 80.2% |
| 20% | 1.0% | +40.3% | +3.09% | 10.12% | 366 | 57.4% | 1.39 | 36.9% / 81.3% |
| 30% | 0.5% | +37.6% | +2.91% | 7.66% | 366 | 57.4% | 1.42 | 33.9% / 100.0% |
| 30% | 1.0% | +54.2% | +3.96% | 12.40% | 366 | 57.4% | 1.40 | 47.7% / 100.0% |
| QQQ-only, 10% / 0.5% | | +8.6% | +0.74% | 1.98% | 93 | 62.4% | 1.77 | — |

How to read this:

- **Nothing about the edge changes.** Identical trades, identical win
  rate, profit factor flat at 1.39–1.43. Sizing is a volume knob, not
  an improvement. Even the largest cell (+54.2%, 3.96%/yr) earns less
  than half the passive benchmarks' return, at 12.4% drawdown.
- **At v1's 10% cap, the risk parameter barely matters** (cap bound
  349 of 366 fills; doubling risk to 1% adds only +0.3pp total). The
  cap, not the risk budget, is what keeps v1 small. At 20–30% caps
  with 0.5% risk, the risk budget becomes the binding constraint
  (203 and 295 of 366 fills respectively).
- **Cash binds at 30% caps** (12 fills trimmed at 0.5% risk, 64 at
  1.0%; max exposure hits 100%). Four 30% positions don't fit in one
  account, so results there partly reflect the arbitrary SPY→IWM fill
  order — another reason not to treat that cell as a design.
- **Risk limits vs size are incoherent at larger cells.** First
  kill-switch (5% drawdown) breach: base 2023-03-09; 20%/0.5%
  2016-05-06; 30%/1.0% 2015-12-31. Days at/beyond the 1% daily-loss
  limit (close-to-close): base 1; 20%/1.0% 40; 30%/1.0% 80. The agent
  as coded would halt and stay halted, so those headline returns were
  never actually available under the stated risk rules. Scaling size
  up would require deliberately rescaling the kill switch and daily
  limit too — a risk-appetite decision, not something this backtest
  can justify.
- The 20%/0.5% cell has the best return-per-drawdown (~5.0) in this
  sample. That is exactly the kind of in-sample pattern that
  evaporates out of sample; it is reported for completeness, not as a
  recommendation.
- **QQQ-only** (+8.6%, 1.98% drawdown, profit factor 1.77) is simply
  the v1 standalone QQQ result. It deploys at most 10% of the account
  and concentrates everything in one symbol chosen with hindsight.
  Not a basis for changing the universe.

## 3. Split-sample check: 2015–2020 vs 2021–2026 (base case)

This is a subperiod split of one fixed-parameter run — parameters were
not fitted on the first period, so it is **not** a true walk-forward
or out-of-sample test. It only asks whether performance was stable
across the two halves. Both views are shown: trade P&L by **entry
date**, and **equity-curve** return/drawdown within each period
(split at the 2020-12-31 close, equity $112,397).

| Period | Trades (by entry) | P&L by entry | Win rate | Profit factor | Equity return | Equity max DD | CAGR |
|---|---|---|---|---|---|---|---|
| 2015-10-19 → 2020-12-31 (~5.2 yrs) | 166 | +$12,773 | 57.8% | 1.75 | +12.4% | 3.67% | +2.27%/yr |
| 2021-01-01 → 2026-12-15 (~5.9 yrs) | 200 | +$6,226 | 57.0% | 1.22 | +5.9% | 5.14% | +0.97%/yr |

- The second period earned about half the annual return with a deeper
  drawdown, despite more trades. Per symbol (entry-date P&L), IWM
  flipped negative after 2020 (−$1,012, as in v1) and QQQ's
  contribution fell from +$4,990 to +$3,774; SPY and DIA were roughly
  flat across halves.
- For context, the 40% SPY benchmark returned +41.5% in the first
  period and +56.9% in the second — passive did not decay the way the
  strategy did. Whether the strategy's decay is regime change or luck
  running out cannot be settled with one split of one sample; either
  way it argues against sizing up.

## Limitations

- **In-sample throughout.** One universe, one parameter set, one
  mostly-bull-market window (COVID crash and 2022 bear included; no
  prolonged sideways/bear regime). The sensitivity grid and QQQ's
  strength are descriptions of this history, not evidence about the
  future. No true walk-forward/out-of-sample validation exists yet.
- **Selection bias.** Four large surviving ETFs chosen today; QQQ-only
  in particular is a hindsight pick.
- **Risk rules not enforced in-simulation** (daily-loss limit, kill
  switch), as in v1. Diagnostics show even the base case would have
  tripped the kill switch once; enforced behaviour would differ and
  depends on a restart policy that doesn't exist yet.
- **Costs are optimistic.** 5 bps/side, $0 fees, no spreads beyond
  slippage, no FX conversion, wire fees, or taxes (for an
  India-resident investor: LRS/TCS, US dividend withholding, Indian
  capital gains). V1 showed three of four symbols are near break-even
  at 20 bps slippage; the portfolio inherits that fragility.
- **Cash earns 0%** and benchmarks pay no costs — conventions kept
  from v1 for comparability; both flatter different sides slightly.
- **Dividends** are embedded via adjusted prices; Alpaca paper trading
  does not simulate dividends, so paper results won't match exactly.
- **Daily-bar granularity:** intrabar stop/target order, partial
  fills, halts, and intraday daily-loss breaches are approximated.
  Three signals were skipped because the next open gapped to/below
  the stop.
- **Data quality:** free Yahoo data via an unofficial library;
  adjusted history is rewritten over time, so re-runs won't reproduce
  to the cent.

## Recommendation

1. **Paper-trade v1 as-is** — in a single paper account that means the
   base portfolio above: SPY/QQQ/DIA/IWM, 10% cap, 0.5% risk, max 5
   positions. Its job is to test plumbing, journaling, and your own
   reaction to a multi-position drawdown, not to prove income.
2. **Do not adopt any larger sizing cell**, and do not switch to
   QQQ-only, based on this exploration. No variant improves the edge;
   larger variants only scale drawdown, breach the agent's own risk
   limits earlier and oftener, and still trail passive benchmarks.
   If sizing is ever revisited, it should be after paper-trading
   evidence and a true out-of-sample test — and the kill switch /
   daily limit must be rescaled deliberately at the same time.
3. **Decide the kill-switch restart policy before paper trading
   starts.** The base backtest tripped the 5% switch in March 2023
   after a 16-month peak-to-trough slide. In paper, treat a trip as
   data: define in advance whether the agent restarts, after what
   review, and whether peak equity resets.
4. **Keep the passive comparison in view.** Over this window, simply
   holding 40% in SPY (or 10% in each ETF) with 60% cash returned
   ~6× the base strategy with better return per unit of drawdown. If
   the goal is investment income rather than learning to trade, the
   evidence here still favours owning diversified ETFs. That is a
   decision for Bhanupraveen; this report only prices the trade-off.
5. **No live trading** on this evidence, consistent with `BACKTEST.md`.

## Reproducing

```bash
cd us-swing-trading-agent
python3 agent/portfolio_backtest.py   # writes data/v2_results.json
python3 -m unittest discover -s tests -v
```

New files: `agent/portfolio_backtest.py` (portfolio engine, benchmarks,
subperiod split), `tests/test_portfolio_backtest.py` (6 tests: shared
cash, max positions, no pyramiding, gap-through-stop, date alignment,
benchmark math), `data/v2_results.json` (machine-readable results).
The full test suite passes, including the 6 new portfolio tests; no
v1 strategy, risk, or backtest code was changed for this exploration.
