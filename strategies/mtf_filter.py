"""
Multi-Timeframe (MTF) 15m Trend Filter
Resamples existing 5m DataFrame to 15m candles (zero extra API calls)
and returns the 15m trend direction using EMA 9 vs EMA 21.
"""
import pandas as pd


def get_15m_trend(df: pd.DataFrame) -> str:
    """Returns 'BULLISH', 'BEARISH', or 'NEUTRAL'."""
    if df is None or len(df) < 15 or "close" not in df.columns:
        return "NEUTRAL"
    try:
        work = df.copy()
        ts_col = next((c for c in ("timestamp", "ts", "datetime", "date") if c in work.columns), None)
        if ts_col:
            work["_dt"] = pd.to_datetime(work[ts_col], errors="coerce")
            work = work.dropna(subset=["_dt"]).set_index("_dt")
            closes_15m = work["close"].astype(float).resample("15min").last().dropna()
        else:
            # Fallback: group every 3 rows as one 15m candle
            closes_15m = work["close"].astype(float).iloc[::3]

        if len(closes_15m) < 5:
            return "NEUTRAL"

        ema9 = closes_15m.ewm(span=9, adjust=False).mean()
        ema21 = closes_15m.ewm(span=21, adjust=False).mean()
        if float(ema9.iloc[-1]) > float(ema21.iloc[-1]):
            return "BULLISH"
        if float(ema9.iloc[-1]) < float(ema21.iloc[-1]):
            return "BEARISH"
        return "NEUTRAL"
    except Exception:
        return "NEUTRAL"
