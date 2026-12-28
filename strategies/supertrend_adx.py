"""
Supertrend + ADX Strong Trend Filter Strategy
- BUY_CE: Supertrend direction == 1 (Bullish) and ADX > threshold (default 25)
- BUY_PE: Supertrend direction == -1 (Bearish) and ADX > threshold (default 25)
"""
from dataclasses import dataclass
import pandas as pd
import numpy as np


@dataclass
class SupertrendADXSignal:
    action: str          # "BUY_CE", "BUY_PE", or "HOLD"
    supertrend_dir: int  # 1 (Up), -1 (Down), 0 (Unknown)
    adx: float
    close: float
    reason: str


def _atr(df: pd.DataFrame, period: int = 10) -> pd.Series:
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def _adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    atr = _atr(df, period=period).replace(0, np.nan)
    plus_di = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / period, adjust=False).mean() / atr
    minus_di = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / period, adjust=False).mean() / atr
    dx = (100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)).fillna(0.0)
    return dx.ewm(alpha=1 / period, adjust=False).mean()


def _supertrend_dir(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0) -> pd.Series:
    hl2 = (df["high"].astype(float) + df["low"].astype(float)) / 2.0
    atr = _atr(df, period=period).fillna(0.0)
    close = df["close"].astype(float)
    upper = hl2 + multiplier * atr
    lower = hl2 - multiplier * atr

    direction = pd.Series(1, index=df.index, dtype=int)
    for i in range(1, len(df)):
        if close.iloc[i] > upper.iloc[i - 1]:
            direction.iloc[i] = 1
        elif close.iloc[i] < lower.iloc[i - 1]:
            direction.iloc[i] = -1
        else:
            direction.iloc[i] = direction.iloc[i - 1]
    return direction


def check_supertrend_adx(df: pd.DataFrame, adx_threshold: float = 25.0) -> SupertrendADXSignal:
    if df is None or len(df) < 20 or not {"high", "low", "close"}.issubset(df.columns):
        return SupertrendADXSignal("HOLD", 0, 0.0, 0.0, "insufficient_candles")

    st_dir = _supertrend_dir(df)
    adx_s = _adx(df)
    cur_dir, prev_dir = int(st_dir.iloc[-1]), int(st_dir.iloc[-2])
    cur_adx = round(float(adx_s.iloc[-1]), 2)
    cur_close = round(float(df["close"].iloc[-1]), 2)

    if cur_adx >= adx_threshold:
        if prev_dir == -1 and cur_dir == 1:
            return SupertrendADXSignal("BUY_CE", 1, cur_adx, cur_close, f"st_flip_buy_adx_{cur_adx}")
        if prev_dir == 1 and cur_dir == -1:
            return SupertrendADXSignal("BUY_PE", -1, cur_adx, cur_close, f"st_flip_sell_adx_{cur_adx}")

    return SupertrendADXSignal("HOLD", cur_dir, cur_adx, cur_close, f"no_fresh_strong_trend_adx_{cur_adx}")
