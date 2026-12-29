from datetime import datetime, timedelta

from strategies.mtf_filter import (
    check_mtf_gate,
    compute_mtf_series,
    format_mtf_label,
    get_15m_trend,
    get_mtf_snapshot,
)


def _trend_bars(n: int = 360, step: float = 2.0):
    base = datetime(2026, 12, 1, 9, 15)
    out = []
    px = 24000.0
    for i in range(n):
        day = i // 75
        bar_in_day = i % 75
        ts = base + timedelta(days=day, minutes=bar_in_day * 5)
        px += step
        out.append({"timestamp": ts.isoformat(), "open": px - 1, "high": px + 2, "low": px - 2, "close": px})
    return out


def test_mtf_uptrend_all_three_timeframes():
    bars = _trend_bars(360, step=2.0)
    snap = get_mtf_snapshot(bars)
    assert snap["15m"] == "BULLISH"
    assert snap["30m"] == "BULLISH"
    assert snap["60m"] == "BULLISH"
    assert snap["score"] == 3
    assert get_15m_trend(bars) == "BULLISH"
    assert "15m:B|30m:B|60m:B s=+3" in format_mtf_label(snap)


def test_mtf_no_lookahead_on_forming_bar():
    bars = _trend_bars(300, step=2.0)
    # Append one partial 15m bar (:15) with extreme crash close; closed buckets must NOT change
    last_dt = datetime.fromisoformat(bars[-1]["timestamp"])
    forming_dt = last_dt + timedelta(minutes=5)
    while forming_dt.minute % 15 != 0:
        forming_dt += timedelta(minutes=5)
    snap_before = get_mtf_snapshot(bars)
    crash_bar = {"timestamp": forming_dt.isoformat(), "open": 24600, "high": 24600, "low": 20000, "close": 20000}
    snap_after = get_mtf_snapshot(bars + [crash_bar])
    assert snap_after == snap_before


def test_mtf_gate_modes_by_strategy_family():
    bear_2 = {"15m": "BEARISH", "30m": "BEARISH", "60m": "NEUTRAL", "score": -2}
    bear_3 = {"15m": "BEARISH", "30m": "BEARISH", "60m": "BEARISH", "score": -3}
    assert check_mtf_gate("BUY", bear_2, mode="adaptive", strategy_name="trend_following")[0] is False
    assert check_mtf_gate("BUY", bear_2, mode="adaptive", strategy_name="mean_reversion")[0] is True
    assert check_mtf_gate("BUY", bear_3, mode="adaptive", strategy_name="mean_reversion")[0] is False
    assert check_mtf_gate("SELL", bear_2, mode="aligned", strategy_name="swing_pullback")[0] is True
    assert check_mtf_gate("BUY", bear_2, mode="aligned", strategy_name="swing_pullback")[0] is False
    assert check_mtf_gate("ENTER", bear_3, mode="adaptive", strategy_name="iron_condor")[0] is False
    assert check_mtf_gate("BUY", bear_3, mode="off", strategy_name="trend_following")[0] is True
    assert len(compute_mtf_series(_trend_bars(30, step=1.0))) == 30
