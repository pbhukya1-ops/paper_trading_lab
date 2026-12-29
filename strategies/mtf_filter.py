"""
Universal Causal Multi-Timeframe (MTF) Filter: 15m + 30m + 60m
Resamples strictly CLOSED NSE (09:15-aligned) 5m candles into 15m, 30m, 60m
using EMA 9 vs EMA 21 with zero lookahead / zero repainting.
Supports pandas DataFrame, list[dict], and Sequence[BarEvent].
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

TIMEFRAMES = (15, 30, 60)
DEFAULT_MIN_BARS: Dict[int, int] = {15: 15, 30: 10, 60: 8}

MEAN_REVERSION_STRATEGIES = {
    "mean_reversion", "rsi_mean_reversion", "_rsi_sig", "options_range",
}
NEUTRAL_RANGE_STRATEGIES = {
    "iron_condor", "_ic_sig", "pairs_arbitrage",
}
SKIP_GATE_STRATEGIES = {
    "protective_put", "_pp_sig", "ratio_backspread", "_rb_sig", "calendar_spread", "_cs_sig",
}


def _ema_step(prev: Optional[float], value: float, span: int) -> float:
    alpha = 2.0 / (span + 1.0)
    return value if prev is None else (alpha * value + (1.0 - alpha) * prev)


def _parse_ts(raw: Any) -> Optional[datetime]:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw
    txt = str(raw).strip()
    if not txt:
        return None
    try:
        return datetime.fromisoformat(txt)
    except ValueError:
        return None


def _extract_rows(data: Any) -> List[Tuple[Optional[datetime], float]]:
    if data is None:
        return []
    # pandas DataFrame path without hard pandas dependency
    if hasattr(data, "columns") and hasattr(data, "to_dict"):
        if len(data) == 0 or "close" not in data.columns:
            return []
        ts_col = next((c for c in ("timestamp", "ts", "datetime", "date") if c in data.columns), None)
        out: List[Tuple[Optional[datetime], float]] = []
        for rec in data.to_dict("records"):
            try:
                c = float(rec["close"])
            except (KeyError, TypeError, ValueError):
                continue
            out.append((_parse_ts(rec.get(ts_col)) if ts_col else None, c))
        return out

    rows: List[Tuple[Optional[datetime], float]] = []
    try:
        iterator: Iterable[Any] = data
        for item in iterator:
            if isinstance(item, dict):
                raw_ts = item.get("timestamp") or item.get("ts") or item.get("datetime") or item.get("date")
                raw_c = item.get("close")
            else:
                raw_ts = getattr(item, "timestamp", None)
                raw_c = getattr(item, "close", None)
            if raw_c is None:
                continue
            try:
                c = float(raw_c)
            except (TypeError, ValueError):
                continue
            rows.append((_parse_ts(raw_ts), c))
    except TypeError:
        return []
    return rows


class _ClosedTFState:
    def __init__(self, tf_minutes: int, min_bars: int) -> None:
        self.tf = tf_minutes
        self.step = max(1, tf_minutes // 5)
        self.min_bars = min_bars
        self.ema9: Optional[float] = None
        self.ema21: Optional[float] = None
        self.closed_count = 0
        self.cur_bucket: Any = None
        self.cur_close: Optional[float] = None
        self.cur_finalized = False

    def _commit(self, close_px: float) -> None:
        self.ema9 = _ema_step(self.ema9, close_px, 9)
        self.ema21 = _ema_step(self.ema21, close_px, 21)
        self.closed_count += 1

    def update(self, idx: int, dt: Optional[datetime], close_px: float) -> str:
        if dt is not None:
            # NSE 09:15 market-open alignment
            total_min = dt.hour * 60 + dt.minute - 15
            bucket: Any = (dt.date(), total_min // self.tf)
            is_close = (total_min % self.tf) == (self.tf - 5)
        else:
            bucket = idx // self.step
            is_close = ((idx + 1) % self.step) == 0

        if self.cur_bucket is not None and bucket != self.cur_bucket and (not self.cur_finalized) and self.cur_close is not None:
            self._commit(self.cur_close)

        self.cur_bucket = bucket
        self.cur_close = close_px
        self.cur_finalized = False

        if is_close:
            self._commit(close_px)
            self.cur_finalized = True

        if self.closed_count < self.min_bars or self.ema9 is None or self.ema21 is None:
            return "NEUTRAL"
        if self.ema9 > self.ema21:
            return "BULLISH"
        if self.ema9 < self.ema21:
            return "BEARISH"
        return "NEUTRAL"


def _make_snap(t15: str, t30: str, t60: str) -> Dict[str, Any]:
    vals = (t15, t30, t60)
    score = sum(1 if v == "BULLISH" else (-1 if v == "BEARISH" else 0) for v in vals)
    if score >= 2:
        bias = "BULLISH"
    elif score <= -2:
        bias = "BEARISH"
    else:
        bias = "NEUTRAL"
    return {
        "15m": t15,
        "30m": t30,
        "60m": t60,
        "score": score,
        "bias": bias,
    }


def compute_mtf_series(
    data: Any,
    min_bars_map: Optional[Dict[int, int]] = None,
) -> List[Dict[str, Any]]:
    rows = _extract_rows(data)
    if not rows:
        return []
    mb = dict(DEFAULT_MIN_BARS)
    if min_bars_map:
        mb.update(min_bars_map)
    s15 = _ClosedTFState(15, mb[15])
    s30 = _ClosedTFState(30, mb[30])
    s60 = _ClosedTFState(60, mb[60])
    out: List[Dict[str, Any]] = []
    for i, (dt, c) in enumerate(rows):
        out.append(_make_snap(s15.update(i, dt, c), s30.update(i, dt, c), s60.update(i, dt, c)))
    return out


def get_mtf_snapshot(
    data: Any,
    min_bars_map: Optional[Dict[int, int]] = None,
) -> Dict[str, Any]:
    series = compute_mtf_series(data, min_bars_map=min_bars_map)
    if not series:
        return _make_snap("NEUTRAL", "NEUTRAL", "NEUTRAL")
    return series[-1]


def get_15m_trend(df: Any) -> str:
    """Backward-compatible helper returning closed 15m EMA9/EMA21 trend."""
    return get_mtf_snapshot(df)["15m"]


def format_mtf_label(snap: Dict[str, Any]) -> str:
    def _short(v: str) -> str:
        return "B" if v == "BULLISH" else ("S" if v == "BEARISH" else "N")
    return (
        f"{snap.get('15m', 'NEUTRAL')} "
        f"[15m:{_short(snap.get('15m', 'NEUTRAL'))}|"
        f"30m:{_short(snap.get('30m', 'NEUTRAL'))}|"
        f"60m:{_short(snap.get('60m', 'NEUTRAL'))} "
        f"s={int(snap.get('score', 0)):+d}]"
    )


def _norm_direction(action: str) -> Optional[str]:
    a = (action or "").strip().upper()
    if a in ("BUY", "LONG", "BUY_CE", "BULL", "BULL_CALL_SPREAD"):
        return "BUY"
    if a in ("SELL", "SHORT", "BUY_PE", "BEAR", "BEAR_PUT_SPREAD"):
        return "SELL"
    if "BUY_CE" in a or "BULL" in a or a.startswith("BUY_CALL"):
        return "BUY"
    if "BUY_PE" in a or "BEAR" in a or a.startswith("BUY_PUT"):
        return "SELL"
    return None


def check_mtf_gate(
    action: str,
    snap: Dict[str, Any],
    mode: str = "adaptive",
    strategy_name: str = "",
) -> Tuple[bool, str]:
    m = (mode or "off").strip().lower()
    if m == "off":
        return True, "OK"

    sname = (strategy_name or "").strip().lower()
    if sname in SKIP_GATE_STRATEGIES:
        return True, "OK"

    score = int(snap.get("score", 0))
    t15 = str(snap.get("15m", "NEUTRAL")).upper()

    if sname in NEUTRAL_RANGE_STRATEGIES:
        if abs(score) >= 3:
            return False, f"MTF:neutral_blocked_strong_trend_{score:+d}"
        return True, "OK"

    direction = _norm_direction(action)
    if direction is None:
        return True, "OK"

    if m == "no_counter":
        if (direction == "BUY" and t15 == "BEARISH") or (direction == "SELL" and t15 == "BULLISH"):
            return False, f"MTF15M:blocked_{direction.lower()}_{t15.lower()}"
        return True, "OK"

    if m == "adaptive":
        threshold = 3 if sname in MEAN_REVERSION_STRATEGIES else 2
        if (direction == "BUY" and score <= -threshold) or (direction == "SELL" and score >= threshold):
            return False, f"MTF:adaptive_blocked_{direction.lower()}_s{score:+d}"
        return True, "OK"

    if m == "consensus":
        if (direction == "BUY" and score < 0) or (direction == "SELL" and score > 0):
            return False, f"MTF:consensus_blocked_{direction.lower()}_s{score:+d}"
        return True, "OK"

    if m == "aligned":
        if (direction == "BUY" and score < 2) or (direction == "SELL" and score > -2):
            return False, f"MTF:aligned_blocked_{direction.lower()}_s{score:+d}"
        return True, "OK"

    if m == "strict":
        if (direction == "BUY" and (t15 != "BULLISH" or score < 2)) or (direction == "SELL" and (t15 != "BEARISH" or score > -2)):
            return False, f"MTF:strict_blocked_{direction.lower()}_{t15.lower()}_s{score:+d}"
        return True, "OK"

    return True, "OK"
