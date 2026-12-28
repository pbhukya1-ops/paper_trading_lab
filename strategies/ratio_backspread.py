"""
Ratio Backspread (Volatility / Big-Move Hedge)
- Call Ratio Backspread (Bullish breakout): SELL 1x ATM CE, BUY 2x OTM CE (+width)
- Put Ratio Backspread (Bearish breakdown): SELL 1x ATM PE, BUY 2x OTM PE (-width)
"""
from dataclasses import dataclass
from typing import List, Dict
import pandas as pd


@dataclass
class RatioBackspreadSignal:
    action: str                # "CALL_RATIO_BACKSPREAD", "PUT_RATIO_BACKSPREAD", or "HOLD"
    atm_strike: int
    legs: List[Dict[str, str]]
    reason: str


def _round_to_50(price: float) -> int:
    return int(round(price / 50.0) * 50)


def check_ratio_backspread(df: pd.DataFrame, width: int = 100) -> RatioBackspreadSignal:
    if df is None or len(df) < 20 or not {"high", "low", "close"}.issubset(df.columns):
        return RatioBackspreadSignal("HOLD", 0, [], "insufficient_candles")

    close = df["close"].astype(float)
    spot = float(close.iloc[-1])
    atm = _round_to_50(spot)

    # Strong momentum bar check (> 1.5x average recent candle range)
    ranges = (df["high"].astype(float) - df["low"].astype(float)).iloc[-15:-1]
    avg_range = float(ranges.mean()) if not ranges.empty else 0.0
    curr_range = float(df["high"].iloc[-1]) - float(df["low"].iloc[-1])

    if avg_range > 0 and curr_range >= 1.5 * avg_range:
        open_p = float(df["open"].iloc[-1]) if "open" in df.columns else float(close.iloc[-2])
        if spot > open_p:
            legs = [
                {"side": "SELL", "qty": "1", "option_type": "CE", "strike": str(atm)},
                {"side": "BUY", "qty": "2", "option_type": "CE", "strike": str(atm + width)},
            ]
            return RatioBackspreadSignal("CALL_RATIO_BACKSPREAD", atm, legs, f"bullish_vol_spike_range_{curr_range:.1f}")
        elif spot < open_p:
            legs = [
                {"side": "SELL", "qty": "1", "option_type": "PE", "strike": str(atm)},
                {"side": "BUY", "qty": "2", "option_type": "PE", "strike": str(atm - width)},
            ]
            return RatioBackspreadSignal("PUT_RATIO_BACKSPREAD", atm, legs, f"bearish_vol_spike_range_{curr_range:.1f}")

    return RatioBackspreadSignal("HOLD", atm, [], "no_volatility_spike")
