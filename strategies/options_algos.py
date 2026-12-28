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


# ---------------------------------------------------------------------------
# 4. Nifty-ATM ±2 Straddle (ATM Straddle + 2-Strike OTM Hedge)
# ---------------------------------------------------------------------------
def build_atm_plus_minus_2_straddle(
    df,
    spot_price: float,
    strike_step: int = 50,
    hedge_strikes: int = 2,
    underlying: str = "NIFTY",
) -> dict | None:
    """
    Sell ATM CE + Sell ATM PE, Buy OTM CE (+2 strikes) + Buy OTM PE (-2 strikes).
    For NIFTY (step=50, hedge_strikes=2), hedge offset = 100 pts.
    """
    offset = strike_step * hedge_strikes
    return build_iron_butterfly(df, spot_price=spot_price, wing_width=offset, underlying=underlying) | {
        "strategy": f"ATM_PLUS_MINUS_{hedge_strikes}_STRADDLE"
    }


# ---------------------------------------------------------------------------
# 5. Rolling Straddle (Dynamic Theta-Decay Adjustment)
# ---------------------------------------------------------------------------
class RollingStraddle:
    """
    Enters an ATM Short Straddle (Sell CE + Sell PE).
    Whenever spot moves >= roll_pts away from current anchor strike,
    signals a ROLL (exit old legs, enter new ATM straddle).
    """
    name = "rolling_straddle"

    def __init__(self, roll_pts: float = 100.0):
        self.roll_pts = roll_pts
        self.anchor_spot: float | None = None
        self.active_legs: dict | None = None

    def evaluate(self, df, spot_price: float, underlying: str = "NIFTY") -> dict | None:
        spot = float(spot_price)
        if self.anchor_spot is None or abs(spot - self.anchor_spot) >= self.roll_pts:
            ce = find_atm_option(df, spot_price=spot, option_type="CE", underlying=underlying)
            pe = find_atm_option(df, spot_price=spot, option_type="PE", underlying=underlying)
            if not all([ce, pe]):
                return None

            action_type = "OPEN" if self.anchor_spot is None else "ROLL"
            old_legs = self.active_legs
            self.anchor_spot = spot
            self.active_legs = {
                "strategy": f"ROLLING_STRADDLE_{action_type}",
                "anchor_spot": spot,
                "exit_previous": old_legs["legs"] if old_legs else [],
                "legs": [
                    {"action": "SELL", "opt": ce},
                    {"action": "SELL", "opt": pe},
                ],
            }
            return self.active_legs
        return None



def _pick_option(df, strike: int, option_type: str, underlying: str = "NIFTY"):
    """Selects the nearest-expiry option row matching underlying, strike, and CE/PE."""
    sub = df.copy()
    if "underlying_symbol" in sub.columns:
        sub = sub[sub["underlying_symbol"].astype(str).str.upper() == underlying.upper()]
    elif "trading_symbol" in sub.columns:
        sub = sub[sub["trading_symbol"].astype(str).str.upper().str.startswith(underlying.upper())]

    if "instrument_type" in sub.columns:
        sub = sub[sub["instrument_type"].astype(str).str.upper() == option_type.upper()]
    elif "trading_symbol" in sub.columns:
        sub = sub[sub["trading_symbol"].astype(str).str.upper().str.endswith(option_type.upper())]

    if "strike_price" in sub.columns:
        sub = sub[sub["strike_price"].astype(float) == float(strike)]

    if sub.empty:
        return None
    if "expiry_date" in sub.columns:
        from datetime import date
        today_str = date.today().isoformat()
        sub = sub.sort_values("expiry_date")
        future_sub = sub[sub["expiry_date"].astype(str).str[:10] > today_str]
        if not future_sub.empty:
            sub = future_sub
    return sub.iloc[0].to_dict()

# --- NEW QUANT ALGOS (₹30K–₹50K Range) ---

def vwap_9ema_option_buying(
    instruments_df,
    spot_price: float,
    vwap: float,
    ema9: float,
):
    """
    VWAP + 9 EMA Trend-Based Option Buying (NIFTY ATM CE/PE).
    - Bullish: Spot > VWAP and Spot > 9 EMA -> BUY ATM CE
    - Bearish: Spot < VWAP and Spot < 9 EMA -> BUY ATM PE
    """
    atm = int(round(spot_price / 50.0) * 50)
    if spot_price > vwap and spot_price > ema9:
        side = "CE"
    elif spot_price < vwap and spot_price < ema9:
        side = "PE"
    else:
        return None

    opt = _pick_option(instruments_df, atm, side)
    if not opt:
        return None
    return {
        "strategy": "VWAP_9EMA_OPTION_BUY",
        "legs": [{"action": "BUY", "opt": opt}],
        "meta": {"spot": spot_price, "vwap": vwap, "ema9": ema9, "atm": atm},
    }


def rsi_oversold_put_sell(
    instruments_df,
    spot_price: float,
    rsi14: float,
    threshold: float = 30.0,
):
    """
    RSI Oversold Put Sell (NIFTY 15-min RSI <= 30).
    Sells ATM PE when oversold condition is met.
    """
    if rsi14 > threshold:
        return None
    atm = int(round(spot_price / 50.0) * 50)
    opt = _pick_option(instruments_df, atm, "PE")
    if not opt:
        return None
    return {
        "strategy": "RSI_OVERSOLD_PUT_SELL",
        "legs": [{"action": "SELL", "opt": opt}],
        "meta": {"spot": spot_price, "rsi14": rsi14, "threshold": threshold, "atm": atm},
    }


def nifty_momentum_buy_options(
    instruments_df,
    spot_price: float,
    prev_close: float,
    momentum_pts: float = 25.0,
):
    """
    Nifty Momentum Buy Options (ATM CE/PE).
    Buys ATM CE on upside momentum (+momentum_pts), or ATM PE on downside (-momentum_pts).
    """
    diff = spot_price - prev_close
    if abs(diff) < momentum_pts:
        return None
    atm = int(round(spot_price / 50.0) * 50)
    side = "CE" if diff > 0 else "PE"
    opt = _pick_option(instruments_df, atm, side)
    if not opt:
        return None
    return {
        "strategy": "NIFTY_MOMENTUM_BUY_OPTIONS",
        "legs": [{"action": "BUY", "opt": opt}],
        "meta": {"spot": spot_price, "prev_close": prev_close, "diff": round(diff, 2), "atm": atm},
    }
