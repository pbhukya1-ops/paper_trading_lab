"""
Previous Day High / Low (PDH / PDL) Breakout Strategy
- BUY_CE on fresh break above PDH (short-covering rally potential)
- BUY_PE on fresh break below PDL (long-unwinding / panic sell potential)
"""
from dataclasses import dataclass
import pandas as pd


@dataclass
class PDHPDLSignal:
    action: str          # "BUY_CE", "BUY_PE", or "HOLD"
    pdh: float
    pdl: float
    close: float
    reason: str


def check_pdh_pdl_breakout(df: pd.DataFrame) -> PDHPDLSignal:
    if df is None or len(df) < 10 or not {"high", "low", "close"}.issubset(df.columns):
        return PDHPDLSignal("HOLD", 0.0, 0.0, 0.0, "insufficient_candles")

    work = df.copy()
    ts_col = next((c for c in ("timestamp", "ts", "datetime", "date") if c in work.columns), None)
    if ts_col:
        work["_dt"] = pd.to_datetime(work[ts_col], errors="coerce")
        work = work.dropna(subset=["_dt"])
        dates = sorted(work["_dt"].dt.date.unique())
        if len(dates) < 2:
            return PDHPDLSignal("HOLD", 0.0, 0.0, 0.0, "need_prev_day_data")
        prev_df = work[work["_dt"].dt.date == dates[-2]]
        curr_df = work[work["_dt"].dt.date == dates[-1]]
    else:
        mid = len(work) // 2
        prev_df, curr_df = work.iloc[:mid], work.iloc[mid:]

    if prev_df.empty or len(curr_df) < 2:
        return PDHPDLSignal("HOLD", 0.0, 0.0, 0.0, "insufficient_session_candles")

    pdh = float(prev_df["high"].max())
    pdl = float(prev_df["low"].min())
    last_close = float(curr_df["close"].iloc[-1])
    prev_close = float(curr_df["close"].iloc[-2])

    if prev_close <= pdh and last_close > pdh:
        return PDHPDLSignal("BUY_CE", round(pdh, 2), round(pdl, 2), round(last_close, 2), f"pdh_breakout_above_{pdh:.2f}")
    if prev_close >= pdl and last_close < pdl:
        return PDHPDLSignal("BUY_PE", round(pdh, 2), round(pdl, 2), round(last_close, 2), f"pdl_breakdown_below_{pdl:.2f}")

    return PDHPDLSignal("HOLD", round(pdh, 2), round(pdl, 2), round(last_close, 2), "inside_or_no_fresh_pdh_pdl_break")
