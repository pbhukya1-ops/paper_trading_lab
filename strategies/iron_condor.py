"""
Safe Iron Condor (Defined-Risk OTM Option Selling)
- SELL OTM CE (+short_dist), BUY further OTM CE (+short_dist + wing_width)
- SELL OTM PE (-short_dist), BUY further OTM PE (-short_dist - wing_width)
- Triggers in low-volatility / range-bound conditions (RSI neutral 40-60).
"""
from dataclasses import dataclass
from typing import List, Dict
import pandas as pd


@dataclass
class IronCondorSignal:
    action: str                # "IRON_CONDOR" or "HOLD"
    atm_strike: int
    legs: List[Dict[str, str]]
    reason: str


def _round_to_50(price: float) -> int:
    return int(round(price / 50.0) * 50)


def check_iron_condor(df: pd.DataFrame, short_dist: int = 200, wing_width: int = 100) -> IronCondorSignal:
    if df is None or len(df) < 15 or "close" not in df.columns:
        return IronCondorSignal("HOLD", 0, [], "insufficient_candles")

    close = df["close"].astype(float)
    delta = close.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi = float((100.0 - (100.0 / (1.0 + rs))).fillna(50.0).iloc[-1])

    spot = float(close.iloc[-1])
    atm = _round_to_50(spot)

    if 42.0 <= rsi <= 58.0:
        legs = [
            {"side": "SELL", "option_type": "CE", "strike": str(atm + short_dist)},
            {"side": "BUY",  "option_type": "CE", "strike": str(atm + short_dist + wing_width)},
            {"side": "SELL", "option_type": "PE", "strike": str(atm - short_dist)},
            {"side": "BUY",  "option_type": "PE", "strike": str(atm - short_dist - wing_width)},
        ]
        return IronCondorSignal("IRON_CONDOR", atm, legs, f"range_bound_rsi_{rsi:.1f}")

    return IronCondorSignal("HOLD", atm, [], f"not_range_bound_rsi_{rsi:.1f}")
