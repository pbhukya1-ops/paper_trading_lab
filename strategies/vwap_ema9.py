"""
VWAP + 9 EMA Option Buying Strategy (Trend Following)
- BUY_CE: Close > VWAP and 9 EMA crosses above VWAP (or Close > EMA9 > VWAP with rising volume)
- BUY_PE: Close < VWAP and 9 EMA crosses below VWAP (or Close < EMA9 < VWAP with rising volume)
"""
from dataclasses import dataclass
import pandas as pd


@dataclass
class VWAPEMASignal:
    action: str          # "BUY_CE", "BUY_PE", or "HOLD"
    close: float
    vwap: float
    ema9: float
    reason: str


def compute_vwap(df: pd.DataFrame) -> pd.Series:
    typical = (df["high"].astype(float) + df["low"].astype(float) + df["close"].astype(float)) / 3.0
    vol = df["volume"].astype(float).replace(0, 1.0) if "volume" in df.columns else pd.Series(1.0, index=df.index)
    return (typical * vol).cumsum() / vol.cumsum()


def check_vwap_ema9(df: pd.DataFrame) -> VWAPEMASignal:
    if df is None or len(df) < 12 or not {"high", "low", "close"}.issubset(df.columns):
        return VWAPEMASignal("HOLD", 0.0, 0.0, 0.0, "insufficient_candles")

    work = df.copy()
    close = work["close"].astype(float)
    vwap = compute_vwap(work)
    ema9 = close.ewm(span=9, adjust=False).mean()

    c_now, v_now, e_now = float(close.iloc[-1]), float(vwap.iloc[-1]), float(ema9.iloc[-1])
    e_prev, v_prev = float(ema9.iloc[-2]), float(vwap.iloc[-2])

    vol_ok = True
    if "volume" in work.columns and len(work) >= 10:
        avg_vol = float(work["volume"].astype(float).iloc[-10:-1].mean())
        vol_ok = float(work["volume"].astype(float).iloc[-1]) >= (0.8 * avg_vol) if avg_vol > 0 else True

    if e_prev <= v_prev and e_now > v_now and c_now > v_now and vol_ok:
        return VWAPEMASignal("BUY_CE", round(c_now, 2), round(v_now, 2), round(e_now, 2), "ema9_crossed_above_vwap")
    if e_prev >= v_prev and e_now < v_now and c_now < v_now and vol_ok:
        return VWAPEMASignal("BUY_PE", round(c_now, 2), round(v_now, 2), round(e_now, 2), "ema9_crossed_below_vwap")

    return VWAPEMASignal("HOLD", round(c_now, 2), round(v_now, 2), round(e_now, 2), "no_vwap_ema9_cross")
