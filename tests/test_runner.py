import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from alpaca_paper import PAPER_BASE_URL, AlpacaPaperClient
from runner import to_bars


class TestToBars(unittest.TestCase):
    def test_drops_partial_today_bar(self):
        rows = [
            {"t": "2026-12-15T05:00:00Z", "o": 1, "h": 2, "l": 1, "c": 2, "v": 10},
            {"t": "2026-12-16T05:00:00Z", "o": 2, "h": 3, "l": 2, "c": 3, "v": 10},
        ]
        bars = to_bars(rows, drop_date="2026-12-16")
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].date, "2026-12-15")


class TestPaperSafety(unittest.TestCase):
    def _client(self):
        with mock.patch.dict(os.environ, {
            "ALPACA_API_KEY": "test-key",
            "ALPACA_SECRET_KEY": "test-secret",
        }):
            return AlpacaPaperClient()

    def test_trading_base_url_is_paper(self):
        self.assertEqual(PAPER_BASE_URL, "https://paper-api.alpaca.markets")

    def test_orders_blocked_without_env_switch(self):
        client = self._client()
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                client.submit_bracket_buy("SPY", 1, 90.0, 120.0)

    def test_bracket_payload(self):
        client = self._client()
        captured = {}

        def fake_request(method, base_url, path, body=None, params=None):
            captured.update(method=method, base_url=base_url,
                            path=path, body=body)
            return {"id": "order-1"}

        client._request = fake_request
        with mock.patch.dict(os.environ, {"ALLOW_PAPER_ORDERS": "true"}):
            client.submit_bracket_buy("SPY", 5, 90.0, 120.0,
                                      client_order_id="swing-SPY-2026-12-16")
        self.assertEqual(captured["base_url"], PAPER_BASE_URL)
        self.assertEqual(captured["body"]["order_class"], "bracket")
        self.assertEqual(captured["body"]["time_in_force"], "gtc")
        self.assertEqual(captured["body"]["stop_loss"]["stop_price"], "90.00")
        self.assertEqual(captured["body"]["take_profit"]["limit_price"], "120.00")


if __name__ == "__main__":
    unittest.main()
