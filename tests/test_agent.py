import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from backtest import exit_fill
from risk import RiskHalt, check_can_trade, position_size
from strategy import Bar, entry_signal

RISK = {
    "max_risk_per_trade_pct": 0.5,
    "max_position_pct": 10.0,
    "max_open_positions": 5,
    "daily_loss_limit_pct": 1.0,
    "drawdown_kill_switch_pct": 5.0,
}
STRAT = {
    "fast_ma": 20, "medium_ma": 50, "slow_ma": 200,
    "rsi_period": 14, "rsi_min": 40, "rsi_max": 60,
    "atr_period": 14, "stop_atr_multiple": 2.0,
}


class TestRisk(unittest.TestCase):
    def test_position_size_respects_risk_budget(self):
        # $100k equity, 0.5% risk = $500; $5/share risk -> 100 shares,
        # but 10% max position at $100/share caps it at 100 shares too.
        self.assertEqual(position_size(100_000, 100, 95, RISK), 100)

    def test_position_size_respects_max_position(self):
        # Tight stop would allow 500 shares by risk; value cap allows 100.
        self.assertEqual(position_size(100_000, 100, 99, RISK), 100)

    def test_invalid_stop_rejected(self):
        with self.assertRaises(ValueError):
            position_size(100_000, 100, 101, RISK)

    def test_drawdown_kill_switch(self):
        with self.assertRaises(RiskHalt):
            check_can_trade(94_000, 100_000, 94_500, 0, RISK)

    def test_daily_loss_limit(self):
        with self.assertRaises(RiskHalt):
            check_can_trade(98_900, 100_000, 100_000, 0, RISK)

    def test_max_positions(self):
        with self.assertRaises(RiskHalt):
            check_can_trade(100_000, 100_000, 100_000, 5, RISK)


class TestStrategy(unittest.TestCase):
    def test_not_enough_history(self):
        bars = [Bar("2026-01-01", 100, 101, 99, 100)] * 10
        self.assertEqual(entry_signal(bars, STRAT).action, "none")

    def test_downtrend_no_entry(self):
        bars = []
        price = 300.0
        for i in range(260):
            price *= 0.999
            bars.append(Bar(f"d{i}", price, price * 1.01, price * 0.99, price))
        self.assertEqual(entry_signal(bars, STRAT).action, "none")


class TestBacktestExits(unittest.TestCase):
    CFG = {"strategy": {"max_holding_days": 30}}
    POS = {"entry": 100.0, "stop": 95.0, "target": 115.0}

    def test_gap_through_stop_fills_at_open(self):
        bar = Bar("d", 90.0, 92.0, 89.0, 91.0)
        self.assertEqual(exit_fill(bar, self.POS, 99.0, 1, self.CFG),
                         (90.0, "stop"))

    def test_stop_assumed_before_target_same_bar(self):
        bar = Bar("d", 100.0, 120.0, 90.0, 110.0)
        self.assertEqual(exit_fill(bar, self.POS, 99.0, 1, self.CFG),
                         (95.0, "stop"))

    def test_target_fill(self):
        bar = Bar("d", 100.0, 116.0, 99.0, 114.0)
        self.assertEqual(exit_fill(bar, self.POS, 99.0, 1, self.CFG),
                         (115.0, "target"))


if __name__ == "__main__":
    unittest.main()
