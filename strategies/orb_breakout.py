"""
Opening Range Breakout (ORB — 15 min / 30 min)
- Tracks the High/Low of the opening range (default 09:15 to 09:30 IST).
- Triggers BUY_CE on breakout above range high, BUY_PE on breakdown below range low.
"""
from dataclasses import dataclass
from typing import Optional
import pandas as pd


@dataclass
class ORBSignal:
    action: str          # "BUY_CE", "BUY_PE", or "HOLD"
    range_high: float
    range_low: float
    close: float
    reason: str


def check_orb_breakout(df: pd.DataFrame, range_minutes: int = 15) -> ORBSignal:
    """
    Expects df with 'high', 'low', 'close' columns and a datetime-like index or 'timestamp'/'ts' column.
    Uses the first few candles (e.g., 3 candles for 5-min TF = 15 min ORB).
    """
    if df is None or len(df) < 5:
        return ORBSignal("HOLD", 0.0, 0.0, 0.0, "insufficient_candles")

    work = df.copy()
    # Identify today's opening candles
    ts_col = next((c for c in ("timestamp", "ts", "datetime", "date") if c in work.columns), None)
    if ts_col:
        work["_dt"] = pd.to_datetime(work[ts_col], errors="coerce")
        work = work.dropna(subset=["_dt"])
        if work.empty:
            return ORBSignal("HOLD", 0.0, 0.0, 0.0, "no_valid_timestamps")
        today = work["_dt"].iloc[-1].date()
        today_df = work[work["_dt"].dt.date == today]
        if len(today_df) < 4:
            return ORBSignal("HOLD", 0.0, 0.0, 0.0, "opening_range_forming")
        end_min = 9 * 60 + 15 + range_minutes
        orb_df = today_df[(today_df["_dt"].dt.hour * 60 + today_df["_dt"].dt.minute) < end_min]
        if orb_df.empty:
            orb_df = today_df.iloc[:3]
        range_high = float(orb_df["high"].max())
        range_low = float(orb_df["low"].min())
        last_close = float(today_df["close"].iloc[-1])
        prev_close = float(today_df["close"].iloc[-2])
    else:
        orb_df = work.iloc[:3]
        range_high = float(orb_df["high"].max())
        range_low = float(orb_df["low"].min())
        last_close = float(work["close"].iloc[-1])
        prev_close = float(work["close"].iloc[-2])

    if prev_close <= range_high and last_close > range_high:
        return ORBSignal("BUY_CE", round(range_high, 2), round(range_low, 2), round(last_close, 2), f"orb_{range_minutes}m_breakout_above_{range_high:.2f}")
    if prev_close >= range_low and last_close < range_low:
        return ORBSignal("BUY_PE", round(range_high, 2), round(range_low, 2), round(last_close, 2), f"orb_{range_minutes}m_breakdown_below_{range_low:.2f}")

    return ORBSignal("HOLD", round(range_high, 2), round(range_low, 2), round(last_close, 2), "inside_or_no_fresh_break")
