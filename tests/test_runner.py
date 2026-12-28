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


import io
import json
import urllib.error

from alpaca_paper import AlpacaError, _parse_error
from runner import VERSION, market_day_note, send_alert


class TestRobustnessV11(unittest.TestCase):
    def _client(self):
        with mock.patch.dict(os.environ, {
            "ALPACA_API_KEY": "test-key",
            "ALPACA_SECRET_KEY": "test-secret",
        }):
            return AlpacaPaperClient()

    def test_version_banner(self):
        self.assertEqual(VERSION, "1.1.0")

    def test_suspend_trade_explanation(self):
        e = _parse_error(403, "/v2/orders",
                         '{"code":40310000,"message":'
                         '"new orders are rejected by user request"}')
        self.assertEqual(e.code, 40310000)
        self.assertIn("suspend_trade", e.explain())
        self.assertIn("No order was placed", e.explain())

    def test_get_retries_on_503_then_succeeds(self):
        client = self._client()
        calls = {"n": 0}

        def flaky(req, timeout=None):
            calls["n"] += 1
            if calls["n"] < 3:
                raise urllib.error.HTTPError(
                    req.full_url, 503, "err", {},
                    io.BytesIO(b'{"message":"down"}'))
            return io.BytesIO(b'{"status":"ACTIVE"}')

        sleeps = []
        with mock.patch("alpaca_paper.urllib.request.urlopen", flaky):
            out = client._request("GET", PAPER_BASE_URL, "/v2/account",
                                  _sleep=sleeps.append)
        self.assertEqual(out["status"], "ACTIVE")
        self.assertEqual(calls["n"], 3)
        self.assertEqual(sleeps, [1, 2])

    def test_post_orders_never_retried(self):
        client = self._client()
        calls = {"n": 0}

        def always_503(req, timeout=None):
            calls["n"] += 1
            raise urllib.error.HTTPError(
                req.full_url, 503, "err", {},
                io.BytesIO(b'{"message":"down"}'))

        with mock.patch("alpaca_paper.urllib.request.urlopen", always_503):
            with self.assertRaises(AlpacaError):
                client._request("POST", PAPER_BASE_URL, "/v2/orders",
                                body={"symbol": "SPY"},
                                _sleep=lambda s: None)
        self.assertEqual(calls["n"], 1)

    def test_alert_off_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(send_alert("entry", "hi"))

    def test_alert_posts_when_configured(self):
        captured = {}

        def fake(req, timeout=None):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode())
            return io.BytesIO(b"ok")

        with mock.patch.dict(os.environ,
                             {"ALERT_WEBHOOK_URL": "https://example.test/hook"}):
            with mock.patch("runner.urllib.request.urlopen", fake):
                self.assertTrue(send_alert("entry", "Paper entry SPY"))
        self.assertEqual(captured["body"]["event"], "entry")
        self.assertNotIn("test-secret", json.dumps(captured["body"]))

    def test_holiday_note(self):
        client = mock.Mock()
        client.calendar.return_value = []
        note = market_day_note(client, {"timestamp": "2027-01-01T12:00:00-05:00",
                                        "next_open": "2027-01-04T09:30:00-05:00"})
        self.assertIn("not a US trading day", note)
