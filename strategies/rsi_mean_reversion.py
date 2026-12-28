"""
RSI Oversold/Overbought Mean Reversion Strategy (OTM Put/Call Sell)
- RSI < 30 (Oversold)  -> SELL OTM Put (PE) expecting bounce / Theta decay
- RSI > 70 (Overbought) -> SELL OTM Call (CE) expecting pullback / Theta decay
"""
from dataclasses import dataclass
from typing import Optional
import pandas as pd


@dataclass
class RSISignal:
    action: str          # "SELL_PE", "SELL_CE", or "HOLD"
    rsi: float
    strike_offset: int   # e.g., -100 for OTM PE, +100 for OTM CE
    option_type: Optional[str]  # "PE", "CE", or None
    reason: str


def compute_rsi(closes: pd.Series, period: int = 14) -> pd.Series:
    delta = closes.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, float("nan"))
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def check_rsi_mean_reversion(
    df: pd.DataFrame,
    period: int = 14,
    oversold: float = 30.0,
    overbought: float = 70.0,
    otm_distance: int = 100,
) -> RSISignal:
    """
    Expects df with a 'close' column (5-min or 1-min candles).
    Returns RSISignal for OTM Option Selling.
    """
    if df is None or len(df) < period + 2 or "close" not in df.columns:
        return RSISignal("HOLD", 50.0, 0, None, "insufficient_candles")

    rsi_series = compute_rsi(df["close"].astype(float), period=period)
    latest_rsi = round(float(rsi_series.iloc[-1]), 2)

    if latest_rsi <= oversold:
        return RSISignal(
            action="SELL_PE",
            rsi=latest_rsi,
            strike_offset=-otm_distance,
            option_type="PE",
            reason=f"rsi_oversold_{latest_rsi}_<=_{oversold}",
        )
    if latest_rsi >= overbought:
        return RSISignal(
            action="SELL_CE",
            rsi=latest_rsi,
            strike_offset=otm_distance,
            option_type="CE",
            reason=f"rsi_overbought_{latest_rsi}_>=_{overbought}",
        )

    return RSISignal("HOLD", latest_rsi, 0, None, f"rsi_neutral_{latest_rsi}")


if __name__ == "__main__":
    # Quick self-test with synthetic oversold data
    test_closes = pd.Series([25400 - i * 12 for i in range(25)])
    sig = check_rsi_mean_reversion(pd.DataFrame({"close": test_closes}))
    print("Self-test signal:", sig)
