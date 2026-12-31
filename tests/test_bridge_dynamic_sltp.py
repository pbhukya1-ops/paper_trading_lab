from types import SimpleNamespace

from brokers.tuned_bridge import TunedPaperBridge


class _FakeEngine:
    def __init__(self) -> None:
        self.current_position = None
        self.account_snapshot = {"cash": 100_000.0, "equity": 100_000.0}

    def open_position(self, **kwargs):
        self.current_position = kwargs.get("position")
        return self.current_position

    def close_position(self, exit_price, exit_time):
        self.current_position = None
        return SimpleNamespace(realized_pnl=0.0)


def _make_bridge():
    eng = _FakeEngine()
    bridge = TunedPaperBridge(
        engine=eng,
        lot_size=1,
        capital_fraction=0.5,
        stop_offset=20.0,
        target_offset=30.0,
        logger=None,
        max_trades_per_day=3,
        max_daily_loss=3000.0,
        entry_start="09:30",
        entry_end="14:30",
    )
    bridge._get_capital = lambda: 100_000.0
    bridge._has_momentum = lambda c: True
    bridge._is_sideways_regime = lambda: False
    return bridge, eng


def test_dynamic_sltp_buy_override():
    bridge, eng = _make_bridge()
    bridge.prev_candle = {"timestamp": "2026-12-30T09:55:00", "open": 24000, "high": 24010, "low": 23990, "close": 24005, "symbol": "NSE-NIFTY"}
    candle = {"timestamp": "2026-12-30T10:00:00", "open": 24012, "high": 24025, "low": 24000, "close": 24020, "symbol": "NSE-NIFTY"}
    bridge.handle_candle(candle, signal_side="BUY", sl_offset=30.0, tp_offset=60.0)
    assert bridge.active_entry == 24020.0
    assert bridge.active_sl == 23990.0
    assert bridge.active_tp == 24080.0
    tg = getattr(eng.current_position, "target_geometry", None)
    if isinstance(tg, dict):
        if "stop_offset" in tg:
            assert tg["stop_offset"] == 30.0
        if "target_offset" in tg:
            assert tg["target_offset"] == 60.0
    elif tg is not None:
        if hasattr(tg, "stop_offset"):
            assert tg.stop_offset == 30.0
        if hasattr(tg, "target_offset"):
            assert tg.target_offset == 60.0


def test_dynamic_sltp_sell_override():
    bridge, _ = _make_bridge()
    bridge.prev_candle = {"timestamp": "2026-12-30T09:55:00", "open": 24000, "high": 24010, "low": 23990, "close": 23995, "symbol": "NSE-NIFTY"}
    candle = {"timestamp": "2026-12-30T10:00:00", "open": 23988, "high": 24000, "low": 23975, "close": 23980, "symbol": "NSE-NIFTY"}
    bridge.handle_candle(candle, signal_side="SELL", sl_offset=30.0, tp_offset=60.0)
    assert bridge.active_entry == 23980.0
    assert bridge.active_sl == 24010.0
    assert bridge.active_tp == 23920.0


def test_dynamic_sltp_none_fallback_to_defaults():
    bridge, _ = _make_bridge()
    bridge.prev_candle = {"timestamp": "2026-12-30T09:55:00", "open": 24000, "high": 24010, "low": 23990, "close": 24005, "symbol": "NSE-NIFTY"}
    candle = {"timestamp": "2026-12-30T10:00:00", "open": 24012, "high": 24025, "low": 24000, "close": 24020, "symbol": "NSE-NIFTY"}
    bridge.handle_candle(candle, signal_side="BUY")
    assert bridge.active_sl == 24000.0
    assert bridge.active_tp == 24050.0


def test_dynamic_sltp_invalid_values_fallback():
    bridge, _ = _make_bridge()
    bridge.prev_candle = {"timestamp": "2026-12-30T09:55:00", "open": 24000, "high": 24010, "low": 23990, "close": 24005, "symbol": "NSE-NIFTY"}
    candle = {"timestamp": "2026-12-30T10:00:00", "open": 24012, "high": 24025, "low": 24000, "close": 24020, "symbol": "NSE-NIFTY"}
    bridge.handle_candle(candle, signal_side="BUY", sl_offset=0.0, tp_offset=-10.0)
    assert bridge.active_sl == 24000.0
    assert bridge.active_tp == 24050.0
