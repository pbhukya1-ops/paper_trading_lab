from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence

from backtest.engine import BacktestEngine
from backtest.models import BarEvent, Direction, SignalEvent


def make_sample_bars() -> list[BarEvent]:
    start = datetime(2026, 12, 29, 9, 15)
    ohlcv = [
        # (open, high, low, close, volume)
        (25200, 25215, 25190, 25210, 1200),  # 0
        (25210, 25225, 25205, 25220, 1500),  # 1 -> triggers LONG
        (25222, 25240, 25218, 25235, 1800),  # 2 -> fills LONG @ ~25223
        (25235, 25265, 25230, 25260, 2100),  # 3 -> hits TARGET (25260)
        (25260, 25268, 25245, 25250, 1600),  # 4 -> NO_ACTION
        (25250, 25255, 25235, 25240, 1700),  # 5 -> triggers SHORT
        (25238, 25262, 25232, 25255, 1900),  # 6 -> fills SHORT @ ~25237, hits SL (25257)
        (25255, 25270, 25248, 25265, 1400),  # 7 -> NO_ACTION
    ]
    bars = []
    for i, (o, h, l, c, v) in enumerate(ohlcv):
        bars.append(
            BarEvent(
                timestamp=start + timedelta(minutes=5 * i),
                open=float(o),
                high=float(h),
                low=float(l),
                close=float(c),
                volume=float(v),
                symbol="NIFTY",
            )
        )
    return bars


def dummy_decision(closed_bars: Sequence[BarEvent]) -> SignalEvent:
    n = len(closed_bars)
    last = closed_bars[-1]

    if n == 2:
        return SignalEvent(
            timestamp=last.timestamp,
            symbol=last.symbol,
            direction=Direction.LONG,
            qty=25,
            stop_loss=25200.0,
            target=25260.0,
        )

    if n == 6:
        return SignalEvent(
            timestamp=last.timestamp,
            symbol=last.symbol,
            direction=Direction.SHORT,
            qty=25,
            stop_loss=25257.0,
            target=25200.0,
        )

    return SignalEvent(
        timestamp=last.timestamp,
        symbol=last.symbol,
        direction=Direction.NO_ACTION,
        rejection_reasons=["NO_BREAKOUT", "RSI_OUT_OF_ZONE"] if n % 2 == 0 else ["VOLUME_LOW"],
    )


if __name__ == "__main__":
    bars = make_sample_bars()
    engine = BacktestEngine(decision_fn=dummy_decision, initial_cash=100_000.0)
    result = engine.run(bars)

    print("=== METRICS ===")
    for k, v in result.metrics.items():
        print(f"  {k}: {v}")

    print("\n=== GATE REJECTIONS ===")
    for gate, count in result.gate_rejections.items():
        print(f"  {gate}: {count}")

    print("\n=== TRADES ===")
    for t in result.trades:
        print(
            f"  {t.direction.value} qty={t.qty} "
            f"in={t.entry_price} out={t.exit_price} "
            f"gross={t.gross_pnl} fees={t.total_fees} net={t.net_pnl} "
            f"R={t.r_multiple} reason={t.exit_reason}"
        )

    print("\nSMOKE TEST PASSED!")
