"""
Protective Put / Married Put (Defined-Risk Downside Hedge)
- Assumes a long Futures/Equity position and hedges downside risk by buying an OTM PE.
- Triggers when trend is bullish (EMA9 > EMA21) so a long position benefits from a cheap downside put hedge.
"""
from dataclasses import dataclass
from typing import List, Dict
import pandas as pd


@dataclass
class ProtectivePutSignal:
    action: str                # "PROTECTIVE_PUT" or "HOLD"
    atm_strike: int
    hedge_strike: int
    legs: List[Dict[str, str]]
    reason: str


def _round_to_50(price: float) -> int:
    return int(round(price / 50.0) * 50)


def check_protective_put(df: pd.DataFrame, hedge_offset: int = 150) -> ProtectivePutSignal:
    if df is None or len(df) < 25 or "close" not in df.columns:
        return ProtectivePutSignal("HOLD", 0, 0, [], "insufficient_candles")

    close = df["close"].astype(float)
    ema9 = close.ewm(span=9, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()

    spot = float(close.iloc[-1])
    atm = _round_to_50(spot)
    hedge = atm - hedge_offset

    # Trigger hedge suggestion on fresh bullish crossover
    if float(ema9.iloc[-2]) <= float(ema21.iloc[-2]) and float(ema9.iloc[-1]) > float(ema21.iloc[-1]):
        legs = [
            {"side": "BUY", "option_type": "FUT/EQ", "strike": str(round(spot, 2))},
            {"side": "BUY", "option_type": "PE", "strike": str(hedge)},
        ]
        return ProtectivePutSignal("PROTECTIVE_PUT", atm, hedge, legs, f"bullish_ema_cross_hedge_pe_{hedge}")

    return ProtectivePutSignal("HOLD", atm, hedge, [], "no_fresh_long_hedge_signal")
