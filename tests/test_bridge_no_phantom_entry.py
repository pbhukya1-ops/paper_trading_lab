from pathlib import Path
from app.paper_engine import PaperEngine
from brokers.tuned_bridge import TunedPaperBridge


class _DummyLogger:
    def log_event(self, **kwargs):
        pass


def test_bridge_ignores_none_signal_when_flat():
    engine = PaperEngine()
    bridge = TunedPaperBridge(
        engine=engine,
        lot_size=1,
        capital_fraction=0.5,
        stop_offset=20.0,
        target_offset=30.0,
        logger=_DummyLogger(),
        max_trades_per_day=3,
        max_daily_loss=3000.0,
        entry_start="09:30",
        entry_end="13:30",
    )
    bridge.prev_candle = {
        "timestamp": "2026-12-30 09:35:00",
        "symbol": "NSE-NIFTY",
        "open": 25400.0,
        "high": 25450.0,
        "low": 25390.0,
        "close": 25440.0,
    }
    candle = {
        "timestamp": "2026-12-30 09:40:00",
        "symbol": "NSE-NIFTY",
        "open": 25440.0,
        "high": 25490.0,
        "low": 25430.0,
        "close": 25480.0,
    }
    bridge.handle_candle(candle, signal_side=None)
    assert engine.current_position is None
    assert bridge.active_entry is None


def test_poller_has_pos_ignores_open_position_method():
    engine = PaperEngine()
    assert callable(getattr(engine, "open_position", None))
    assert not any(
        (_v is not None and not callable(_v))
        for _v in (getattr(engine, _a, None) for _a in ("current_position", "position"))
    )
    src = Path("run_live_poller.py").read_text(encoding="utf-8")
    assert '("current_position", "position", "open_position")' not in src
