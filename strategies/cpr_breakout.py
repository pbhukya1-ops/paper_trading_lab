"""
Central Pivot Range (CPR) Breakout Strategy
- Calculates Pivot (P), BC, TC from the previous trading session's H/L/C.
- Narrow CPR (< 0.25% of spot) favors breakout trending moves.
"""
from dataclasses import dataclass
import pandas as pd


@dataclass
class CPRSignal:
    action: str          # "BUY_CE", "BUY_PE", or "HOLD"
    tc: float
    bc: float
    pivot: float
    cpr_type: str        # "NARROW", "WIDE", or "NORMAL"
    reason: str


def check_cpr_breakout(df: pd.DataFrame) -> CPRSignal:
    if df is None or len(df) < 10 or not {"high", "low", "close"}.issubset(df.columns):
        return CPRSignal("HOLD", 0.0, 0.0, 0.0, "NORMAL", "insufficient_candles")

    work = df.copy()
    ts_col = next((c for c in ("timestamp", "ts", "datetime", "date") if c in work.columns), None)
    if ts_col:
        work["_dt"] = pd.to_datetime(work[ts_col], errors="coerce")
        work = work.dropna(subset=["_dt"])
        dates = sorted(work["_dt"].dt.date.unique())
        if len(dates) < 2:
            return CPRSignal("HOLD", 0.0, 0.0, 0.0, "NORMAL", "need_prev_day_data")
        prev_df = work[work["_dt"].dt.date == dates[-2]]
        curr_df = work[work["_dt"].dt.date == dates[-1]]
    else:
        mid = len(work) // 2
        prev_df, curr_df = work.iloc[:mid], work.iloc[mid:]

    if prev_df.empty or len(curr_df) < 2:
        return CPRSignal("HOLD", 0.0, 0.0, 0.0, "NORMAL", "insufficient_session_candles")

    h, l, c = float(prev_df["high"].max()), float(prev_df["low"].min()), float(prev_df["close"].iloc[-1])
    pivot = (h + l + c) / 3.0
    bc = (h + l) / 2.0
    tc = (pivot - bc) + pivot
    top, bot = max(tc, bc), min(tc, bc)

    width_pct = abs(top - bot) / pivot * 100.0 if pivot > 0 else 0.0
    cpr_type = "NARROW" if width_pct < 0.25 else ("WIDE" if width_pct > 0.6 else "NORMAL")

    last_close = float(curr_df["close"].iloc[-1])
    prev_close = float(curr_df["close"].iloc[-2])

    if prev_close <= top and last_close > top:
        return CPRSignal("BUY_CE", round(top, 2), round(bot, 2), round(pivot, 2), cpr_type, f"cpr_tc_breakout_{cpr_type}")
    if prev_close >= bot and last_close < bot:
        return CPRSignal("BUY_PE", round(top, 2), round(bot, 2), round(pivot, 2), cpr_type, f"cpr_bc_breakdown_{cpr_type}")

    return CPRSignal("HOLD", round(top, 2), round(bot, 2), round(pivot, 2), cpr_type, "inside_or_no_fresh_cpr_break")
