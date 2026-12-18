"""Trend + pullback swing strategy on daily bars (long only)."""
from dataclasses import dataclass


@dataclass
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


def sma(values, period):
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def rsi(closes, period=14):
    if len(closes) <= period:
        return None
    gains, losses = [], []
    for i in range(-period, 0):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def atr(bars, period=14):
    if len(bars) <= period:
        return None
    ranges = []
    for i in range(-period, 0):
        bar, prev = bars[i], bars[i - 1]
        ranges.append(max(
            bar.high - bar.low,
            abs(bar.high - prev.close),
            abs(bar.low - prev.close),
        ))
    return sum(ranges) / period


@dataclass
class Signal:
    action: str  # "enter_long" or "none"
    reason: str
    stop_price: float | None = None


def entry_signal(bars, cfg):
    """Return an entry signal only when every trend/pullback rule holds."""
    closes = [b.close for b in bars]
    price = closes[-1]
    fast = sma(closes, cfg["fast_ma"])
    medium = sma(closes, cfg["medium_ma"])
    slow = sma(closes, cfg["slow_ma"])
    r = rsi(closes, cfg["rsi_period"])
    a = atr(bars, cfg["atr_period"])
    if None in (fast, medium, slow, r, a):
        return Signal("none", "not enough history")
    if price <= slow:
        return Signal("none", "price below 200-day average")
    if medium <= slow:
        return Signal("none", "50-day average below 200-day average")
    if not (cfg["rsi_min"] <= r <= cfg["rsi_max"]):
        return Signal("none", f"RSI {r:.1f} outside pullback zone")
    if price <= fast:
        return Signal("none", "price below 20-day average")
    stop = price - cfg["stop_atr_multiple"] * a
    return Signal("enter_long", "uptrend pullback resuming", stop_price=stop)
