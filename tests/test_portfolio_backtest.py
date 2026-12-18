import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from portfolio_backtest import benchmark, run_portfolio  # noqa: E402
from strategy import Bar  # noqa: E402

CFG = {
    "backtest": {"slippage_bps": 5, "fee_per_trade_usd": 0.0},
    "risk": {
        "max_risk_per_trade_pct": 10.0,
        "max_position_pct": 60.0,
        "max_open_positions": 5,
        "daily_loss_limit_pct": 1.0,
        "drawdown_kill_switch_pct": 5.0,
    },
    "strategy": {
        "fast_ma": 2, "medium_ma": 3, "slow_ma": 0,
        "rsi_period": 14, "rsi_min": 40, "rsi_max": 60,
        "atr_period": 14, "stop_atr_multiple": 2.0,
        "take_profit_r": 3.0, "max_holding_days": 30,
    },
}


def flat_bars(n=5, price=100.0):
    return [Bar(f"2020-01-{i + 1:02d}", price, price, price, price)
            for i in range(n)]


class TestPortfolioBacktest(unittest.TestCase):
    def test_shared_cash_limits_second_fill(self):
        # $1,000 account, 60% cap each: first symbol takes 5 shares
        # (~$500), second is cut to 4 by available cash, not by cap.
        bars = {"AAA": flat_bars(), "BBB": flat_bars()}
        signals = {"AAA": [90.0] + [None] * 4,
                   "BBB": [90.0] + [None] * 4}
        result = run_portfolio(bars, CFG, starting_equity=1_000.0,
                               signals=signals)
        qtys = {t["symbol"]: t["qty"] for t in result["trade_log"]}
        self.assertEqual(qtys, {"AAA": 5, "BBB": 4})
        self.assertEqual(result["sizing_binding"]["cash_bound"], 1)
        # Entries fill at the next bar's open plus 5 bps slippage.
        for trade in result["trade_log"]:
            self.assertEqual(trade["entry_date"], "2020-01-02")
            self.assertAlmostEqual(trade["entry"], 100.05)

    def test_max_positions_enforced(self):
        cfg = copy.deepcopy(CFG)
        cfg["risk"]["max_open_positions"] = 2
        cfg["risk"]["max_position_pct"] = 10.0
        bars = {s: flat_bars() for s in ("AAA", "BBB", "CCC")}
        signals = {s: [90.0] + [None] * 4 for s in bars}
        result = run_portfolio(bars, cfg, starting_equity=10_000.0,
                               signals=signals)
        self.assertEqual(result["trades"], 2)
        self.assertEqual(result["max_concurrent_positions"], 2)

    def test_no_pyramiding_one_position_per_symbol(self):
        # Signal every day, flat price, 2-day time stop: entries on
        # day 2 and day 5 only, never two positions at once.
        cfg = copy.deepcopy(CFG)
        cfg["strategy"]["max_holding_days"] = 2
        bars = {"AAA": flat_bars(6)}
        signals = {"AAA": [90.0] * 6}
        result = run_portfolio(bars, cfg, starting_equity=10_000.0,
                               signals=signals)
        self.assertEqual([t["entry_date"] for t in result["trade_log"]],
                         ["2020-01-02", "2020-01-05"])
        self.assertEqual(result["max_concurrent_positions"], 1)

    def test_gap_through_stop_fills_at_open(self):
        bars = {"AAA": [
            Bar("2020-01-01", 100.0, 100.0, 100.0, 100.0),
            Bar("2020-01-02", 100.0, 100.0, 100.0, 100.0),
            Bar("2020-01-03", 80.0, 82.0, 79.0, 81.0),
            Bar("2020-01-04", 81.0, 81.0, 81.0, 81.0),
        ]}
        signals = {"AAA": [90.0, None, None, None]}
        result = run_portfolio(bars, CFG, starting_equity=10_000.0,
                               signals=signals)
        trade = result["trade_log"][0]
        self.assertEqual(trade["reason"], "stop")
        self.assertAlmostEqual(trade["exit"], 80.0 * (1 - 0.0005))

    def test_misaligned_dates_rejected(self):
        bars = {"AAA": flat_bars(3),
                "BBB": [Bar("2021-01-01", 1, 1, 1, 1)] * 3}
        with self.assertRaises(ValueError):
            run_portfolio(bars, CFG, signals={"AAA": [None] * 3,
                                              "BBB": [None] * 3})

    def test_benchmark_partial_allocation(self):
        cfg = copy.deepcopy(CFG)
        cfg["strategy"]["slow_ma"] = 1
        bars = {"AAA": [Bar("d0", 50, 50, 50, 50),
                        Bar("d1", 100, 100, 100, 100),
                        Bar("d2", 200, 200, 200, 200)]}
        result = benchmark(bars, {"AAA": 0.4}, cfg,
                           starting_equity=1_000.0)
        # 40% invested doubling = +40% on the account, 60% idle cash.
        self.assertEqual(result["return_pct"], 40.0)
        self.assertEqual(result["max_drawdown_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
