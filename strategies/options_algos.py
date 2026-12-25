"""
Options Algo Strategies for paper_trading_lab:
1. Iron Butterfly / Bear Put Spread (Classic hedged intraday spreads)
2. VT_917 Anchored Option Selling (9:17 AM close +/- 35 pts range-bound theta decay)
3. Lorentzian KNN Selling (ML-style distance classification on 15m candles -> ATM sell + OTM hedge)
"""
from __future__ import annotations
import math
from typing import Any
from options_helper import find_atm_option


def _get_close(candle: Any) -> float:
    return float(candle.get("close", 0.0) if isinstance(candle, dict) else getattr(candle, "close", 0.0))


def _get_ohlc(candle: Any) -> tuple[float, float, float, float]:
    if isinstance(candle, dict):
        return float(candle["open"]), float(candle["high"]), float(candle["low"]), float(candle["close"])
    return float(candle.open), float(candle.high), float(candle.low), float(candle.close)


# ---------------------------------------------------------------------------
# 1A. Iron Butterfly (Neutral, Low/Moderate Risk, Intraday Theta Decay)
# ---------------------------------------------------------------------------
def build_iron_butterfly(df, spot_price: float, wing_width: int = 200, underlying: str = "NIFTY") -> dict | None:
    """
    Sell ATM CE + Sell ATM PE, Buy OTM CE (+wing) + Buy OTM PE (-wing).
    """
    short_ce = find_atm_option(df, spot_price=spot_price, option_type="CE", underlying=underlying)
    short_pe = find_atm_option(df, spot_price=spot_price, option_type="PE", underlying=underlying)
    long_ce = find_atm_option(df, spot_price=spot_price + wing_width, option_type="CE", underlying=underlying)
    long_pe = find_atm_option(df, spot_price=spot_price - wing_width, option_type="PE", underlying=underlying)

    if not all([short_ce, short_pe, long_ce, long_pe]):
        return None

    return {
        "strategy": "IRON_BUTTERFLY",
        "legs": [
            {"action": "SELL", "opt": short_ce},
            {"action": "SELL", "opt": short_pe},
            {"action": "BUY", "opt": long_ce},
            {"action": "BUY", "opt": long_pe},
        ],
    }


# ---------------------------------------------------------------------------
# 1B. Bear Put Spread (Bearish, Moderate Risk, Limited Loss)
# ---------------------------------------------------------------------------
def build_bear_put_spread(df, spot_price: float, spread_width: int = 150, underlying: str = "NIFTY") -> dict | None:
    """
    Buy ATM PE + Sell Lower Strike OTM PE (-spread_width).
    """
    long_pe = find_atm_option(df, spot_price=spot_price, option_type="PE", underlying=underlying)
    short_pe = find_atm_option(df, spot_price=spot_price - spread_width, option_type="PE", underlying=underlying)

    if not all([long_pe, short_pe]):
        return None

    return {
        "strategy": "BEAR_PUT_SPREAD",
        "legs": [
            {"action": "BUY", "opt": long_pe},
            {"action": "SELL", "opt": short_pe},
        ],
    }


# ---------------------------------------------------------------------------
# 2. VT_917 Anchored Option Selling (Range-bound Theta Decay)
# ---------------------------------------------------------------------------
class VT917AnchoredSelling:
    """
    Anchors to the 9:17 AM spot close.
    If current spot stays within +/- range_pts (default 35 pts for NIFTY),
    signals short straddle/strangle (SELL ATM CE & PE) with OTM hedge.
    """
    name = "vt_917_anchored"

    def __init__(self, range_pts: float = 35.0, hedge_offset: int = 200):
        self.range_pts = range_pts
        self.hedge_offset = hedge_offset
        self.anchor_price: float | None = None

    def set_anchor(self, price_917: float) -> None:
        self.anchor_price = float(price_917)

    def evaluate(self, df, spot_price: float, underlying: str = "NIFTY") -> dict | None:
        if self.anchor_price is None:
            self.anchor_price = float(spot_price)
            return None

        diff = abs(float(spot_price) - self.anchor_price)
        if diff <= self.range_pts:
            return build_iron_butterfly(df, spot_price=spot_price, wing_width=self.hedge_offset, underlying=underlying)
        return None


# ---------------------------------------------------------------------------
# 3. Lorentzian KNN Selling (Distance-based Classification on Candles)
# ---------------------------------------------------------------------------
def _lorentzian_distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.log(1 + abs(a[0] - b[0])) + math.log(1 + abs(a[1] - b[1]))


def lorentzian_knn_signal(candles: list[Any], k: int = 5, lookback: int = 40) -> str:
    """
    Lightweight Lorentzian KNN classifier using candle return % and range %.
    Returns: 'SELL_PE' (bullish bias), 'SELL_CE' (bearish bias), or 'HOLD'.
    """
    if len(candles) < lookback + 2:
        return "HOLD"

    feats = []
    labels = []
    recent = candles[-(lookback + 1):]
    for i in range(len(recent) - 1):
        o, h, l, c = _get_ohlc(recent[i])
        _, _, _, next_c = _get_ohlc(recent[i + 1])
        ret_pct = ((c - o) / o * 100.0) if o else 0.0
        rng_pct = ((h - l) / o * 100.0) if o else 0.0
        feats.append((ret_pct, rng_pct))
        labels.append(1 if next_c > c else -1)

    current = feats[-1]
    dists = [
        (_lorentzian_distance(current, feats[i]), labels[i])
        for i in range(len(feats) - 1)
    ]
    dists.sort(key=lambda x: x[0])
    vote = sum(lbl for _, lbl in dists[:k])

    if vote >= 2:
        return "SELL_PE"  # Bullish -> sell ATM PE + buy OTM PE hedge
    if vote <= -2:
        return "SELL_CE"  # Bearish -> sell ATM CE + buy OTM CE hedge
    return "HOLD"


def build_lorentzian_hedge(df, spot_price: float, signal: str, hedge_offset: int = 200, underlying: str = "NIFTY") -> dict | None:
    if signal == "SELL_PE":
        short_leg = find_atm_option(df, spot_price=spot_price, option_type="PE", underlying=underlying)
        hedge_leg = find_atm_option(df, spot_price=spot_price - hedge_offset, option_type="PE", underlying=underlying)
    elif signal == "SELL_CE":
        short_leg = find_atm_option(df, spot_price=spot_price, option_type="CE", underlying=underlying)
        hedge_leg = find_atm_option(df, spot_price=spot_price + hedge_offset, option_type="CE", underlying=underlying)
    else:
        return None

    if not all([short_leg, hedge_leg]):
        return None

    return {
        "strategy": f"LORENTZIAN_KNN_{signal}",
        "legs": [
            {"action": "SELL", "opt": short_leg},
            {"action": "BUY", "opt": hedge_leg},
        ],
    }
