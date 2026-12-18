"""Alpaca paper-trading client.

Safety: trading requests go only to the hard-coded paper endpoint, and
order placement additionally requires ALLOW_PAPER_ORDERS=true in the
environment. Keys are read from environment variables only; never
hard-code them and never paste them into chat.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

PAPER_BASE_URL = "https://paper-api.alpaca.markets"
DATA_BASE_URL = "https://data.alpaca.markets"


class AlpacaError(RuntimeError):
    pass


def _orders_enabled():
    return os.environ.get("ALLOW_PAPER_ORDERS") == "true"


class AlpacaPaperClient:
    def __init__(self):
        self.key = (os.environ.get("ALPACA_API_KEY")
                    or os.environ.get("APCA_API_KEY_ID"))
        self.secret = (os.environ.get("ALPACA_SECRET_KEY")
                       or os.environ.get("APCA_API_SECRET_KEY"))
        if not self.key or not self.secret:
            raise RuntimeError(
                "Set ALPACA_API_KEY and ALPACA_SECRET_KEY (your PAPER keys) "
                "as environment variables. See SETUP_LOCAL.md."
            )

    def _request(self, method, base_url, path, body=None, params=None):
        url = base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(
            url,
            method=method,
            data=json.dumps(body).encode() if body else None,
            headers={
                "APCA-API-KEY-ID": self.key,
                "APCA-API-SECRET-KEY": self.secret,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            raise AlpacaError(f"Alpaca HTTP {e.code} on {path}: {detail}") from e
        except urllib.error.URLError as e:
            raise AlpacaError(f"Network error calling Alpaca {path}: {e}") from e

    # --- read-only -------------------------------------------------------
    def account(self):
        return self._request("GET", PAPER_BASE_URL, "/v2/account")

    def clock(self):
        return self._request("GET", PAPER_BASE_URL, "/v2/clock")

    def positions(self):
        return self._request("GET", PAPER_BASE_URL, "/v2/positions")

    def open_orders(self):
        return self._request("GET", PAPER_BASE_URL, "/v2/orders",
                             params={"status": "open", "nested": "true"})

    def daily_bars(self, symbols, days_back=450):
        """Daily bars per symbol from the free IEX feed.

        Returns {symbol: [{t,o,h,l,c,v}, ...]} sorted oldest first.
        """
        start = (date.today() - timedelta(days=days_back)).isoformat()
        bars = {s: [] for s in symbols}
        page_token = None
        while True:
            params = {
                "symbols": ",".join(symbols),
                "timeframe": "1Day",
                "start": start,
                "limit": 10000,
                "feed": "iex",
                "adjustment": "split",
                "sort": "asc",
            }
            if page_token:
                params["page_token"] = page_token
            data = self._request("GET", DATA_BASE_URL, "/v2/stocks/bars",
                                 params=params)
            for symbol, rows in (data.get("bars") or {}).items():
                bars.setdefault(symbol, []).extend(rows)
            page_token = data.get("next_page_token")
            if not page_token:
                return bars

    # --- orders (paper only, explicitly enabled) -------------------------
    def _require_orders_enabled(self):
        if not _orders_enabled():
            raise RuntimeError(
                "Paper orders disabled. Set ALLOW_PAPER_ORDERS=true "
                "explicitly to enable."
            )

    def submit_bracket_buy(self, symbol, qty, stop_price, target_price,
                           client_order_id=None):
        """Market buy with GTC stop-loss + take-profit legs attached."""
        self._require_orders_enabled()
        if qty <= 0:
            raise ValueError("qty must be positive")
        if not (0 < stop_price < target_price):
            raise ValueError("need 0 < stop_price < target_price")
        body = {
            "symbol": symbol,
            "qty": str(int(qty)),
            "side": "buy",
            "type": "market",
            "time_in_force": "gtc",
            "order_class": "bracket",
            "take_profit": {"limit_price": f"{target_price:.2f}"},
            "stop_loss": {"stop_price": f"{stop_price:.2f}"},
        }
        if client_order_id:
            body["client_order_id"] = client_order_id
        return self._request("POST", PAPER_BASE_URL, "/v2/orders", body=body)

    def cancel_order(self, order_id):
        self._require_orders_enabled()
        return self._request("DELETE", PAPER_BASE_URL,
                             f"/v2/orders/{order_id}")

    def close_position(self, symbol):
        self._require_orders_enabled()
        return self._request("DELETE", PAPER_BASE_URL,
                             f"/v2/positions/{symbol}")
