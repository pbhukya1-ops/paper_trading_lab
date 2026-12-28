"""
Calendar / Diagonal Spread (Time-Decay Hedge)
- SELL current-week expiry ATM option, BUY next-week expiry option (same strike for Calendar, OTM for Diagonal).
- Triggers in neutral / range-bound conditions (RSI 45-55).
"""
from dataclasses import dataclass
from typing import List, Dict
import pandas as pd


@dataclass
class CalendarSpreadSignal:
    action: str                # "CALENDAR_CALL", "CALENDAR_PUT", or "HOLD"
    atm_strike: int
    legs: List[Dict[str, str]]
    reason: str


def _round_to_50(price: float) -> int:
    return int(round(price / 50.0) * 50)


def check_calendar_spread(df: pd.DataFrame) -> CalendarSpreadSignal:
    if df is None or len(df) < 15 or "close" not in df.columns:
        return CalendarSpreadSignal("HOLD", 0, [], "insufficient_candles")

    close = df["close"].astype(float)
    delta = close.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi = float((100.0 - (100.0 / (1.0 + rs))).fillna(50.0).iloc[-1])

    spot = float(close.iloc[-1])
    atm = _round_to_50(spot)

    if 45.0 <= rsi <= 55.0:
        legs = [
            {"side": "SELL", "expiry": "CURRENT_WEEK", "option_type": "CE", "strike": str(atm)},
            {"side": "BUY", "expiry": "NEXT_WEEK", "option_type": "CE", "strike": str(atm)},
        ]
        return CalendarSpreadSignal("CALENDAR_CALL", atm, legs, f"neutral_theta_rsi_{rsi:.1f}")

    return CalendarSpreadSignal("HOLD", atm, [], f"not_neutral_rsi_{rsi:.1f}")
