"""
Directional Defined-Risk Debit Spreads:
- Bull Call Spread: BUY ATM CE, SELL (ATM + width) CE
- Bear Put Spread:  BUY ATM PE, SELL (ATM - width) PE
"""
from dataclasses import dataclass
from typing import List, Dict
import pandas as pd


@dataclass
class SpreadSignal:
    action: str                # "BULL_CALL_SPREAD", "BEAR_PUT_SPREAD", or "HOLD"
    atm_strike: int
    legs: List[Dict[str, str]]
    reason: str


def _round_to_50(price: float) -> int:
    return int(round(price / 50.0) * 50)


def check_debit_spread(df: pd.DataFrame, spread_width: int = 100) -> SpreadSignal:
    """
    Uses EMA 9 / EMA 21 strong directional trend to suggest a defined-risk debit spread.
    """
    if df is None or len(df) < 25 or "close" not in df.columns:
        return SpreadSignal("HOLD", 0, [], "insufficient_candles")

    close = df["close"].astype(float)
    ema9 = close.ewm(span=9, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()

    spot = float(close.iloc[-1])
    atm = _round_to_50(spot)

    e9_now, e21_now = float(ema9.iloc[-1]), float(ema21.iloc[-1])
    e9_prev, e21_prev = float(ema9.iloc[-2]), float(ema21.iloc[-2])

    # Fresh bullish trend crossover
    if e9_prev <= e21_prev and e9_now > e21_now and spot > e9_now:
        legs = [
            {"side": "BUY", "option_type": "CE", "strike": str(atm)},
            {"side": "SELL", "option_type": "CE", "strike": str(atm + spread_width)},
        ]
        return SpreadSignal("BULL_CALL_SPREAD", atm, legs, f"ema9_above_ema21_at_{spot:.1f}")

    # Fresh bearish trend crossover
    if e9_prev >= e21_prev and e9_now < e21_now and spot < e9_now:
        legs = [
            {"side": "BUY", "option_type": "PE", "strike": str(atm)},
            {"side": "SELL", "option_type": "PE", "strike": str(atm - spread_width)},
        ]
        return SpreadSignal("BEAR_PUT_SPREAD", atm, legs, f"ema9_below_ema21_at_{spot:.1f}")

    return SpreadSignal("HOLD", atm, [], "no_fresh_spread_signal")
