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
import time
import urllib.request
from datetime import date, timedelta

PAPER_BASE_URL = "https://paper-api.alpaca.markets"
DATA_BASE_URL = "https://data.alpaca.markets"


class AlpacaError(RuntimeError):
    """Alpaca API error with plain-English explanation.

    Attributes: status (HTTP code or None), code (Alpaca error code),
    message (Alpaca's message text).
    """

    def __init__(self, text, status=None, code=None, message=""):
        super().__init__(text)
        self.status = status
        self.code = code
        self.message = message or text

    def explain(self):
        """Human-readable reason + fix hint. Never includes keys."""
        m = (self.message or "").lower()
        if "rejected by user request" in m or "suspend_trade" in m:
            return ("Your Alpaca paper account has trading suspended "
                    "(suspend_trade is ON), so Alpaca rejects all new "
                    "orders. Fix: turn suspend_trade off in account "
                    "configurations (FIX_SUSPEND_TRADE.bat or dashboard), "
                    "then re-run. No order was placed.")
        if "client_order_id" in m and "unique" in m:
            return ("An order with today's ID already exists, so this is "
                    "a duplicate submission. Fix: check open orders in "
                    "Alpaca; do not re-submit. No new order was placed.")
        if "insufficient buying power" in m or "insufficient balance" in m:
            return ("Not enough buying power for this order. Fix: check "
                    "open orders/positions tying up funds. "
                    "No order was placed.")
        if "wash trade" in m:
            return ("Alpaca flagged a possible wash trade against an "
                    "existing open order. Fix: wait for/cancel the "
                    "conflicting open order, then re-run next day.")
        if "not authorized" in m or "unauthorized" in m or self.status == 401:
            return ("Alpaca rejected the keys. Fix: use PAPER keys from "
                    "the Paper Trading dashboard (Key ID starts PK), "
                    "paste carefully with right-click.")
        if self.status == 429:
            return ("Alpaca rate limit hit. Fix: wait a minute and "
                    "re-run once; do not loop.")
        if self.status and self.status >= 500:
            return ("Alpaca server error. Fix: wait and re-run later; "
                    "check open orders first in case anything went through.")
        return (f"Alpaca rejected the request: {self.message}. "
                "No order was placed by this call; check open orders "
                "before re-running.")


def _parse_error(status, path, detail):
    code, message = None, detail
    try:
        parsed = json.loads(detail)
        code = parsed.get("code")
        message = parsed.get("message") or detail
    except (ValueError, AttributeError):
        pass
    return AlpacaError(f"Alpaca HTTP {status} on {path}: {detail}",
                       status=status, code=code, message=message)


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

    # Only idempotent GETs are retried. POST /orders and DELETE are
    # NEVER blind-retried: a retry could duplicate an order that
    # actually went through.
    RETRYABLE_GET_STATUS = {429, 500, 502, 503, 504}
    MAX_GET_RETRIES = 3

    def _request(self, method, base_url, path, body=None, params=None,
                 _sleep=time.sleep):
        url = base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        attempts = self.MAX_GET_RETRIES + 1 if method == "GET" else 1
        last_error = None
        for attempt in range(attempts):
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
                last_error = _parse_error(e.code, path, detail)
                if method != "GET" or e.code not in self.RETRYABLE_GET_STATUS:
                    raise last_error from e
            except urllib.error.URLError as e:
                last_error = AlpacaError(
                    f"Network error calling Alpaca {path}: {e}")
                if method != "GET":
                    raise last_error from e
            if attempt < attempts - 1:
                _sleep(2 ** attempt)  # 1s, 2s, 4s backoff, GET only
        raise last_error

    # --- read-only -------------------------------------------------------
    def account(self):
        return self._request("GET", PAPER_BASE_URL, "/v2/account")

    def clock(self):
        return self._request("GET", PAPER_BASE_URL, "/v2/clock")

    def calendar(self, start, end):
        """Trading days between start/end (ISO dates). Empty = holiday."""
        return self._request("GET", PAPER_BASE_URL, "/v2/calendar",
                             params={"start": start, "end": end})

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
