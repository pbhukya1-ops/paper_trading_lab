from datetime import datetime, timedelta
import json

import risk_guard as rg_mod
from risk_guard import IST, RiskGuard


def _ist(day: int, hh: int, mm: int) -> datetime:
    return datetime(2026, 12, day, hh, mm, tzinfo=IST)


def test_max_trades_per_day():
    rg = RiskGuard(max_trades_per_day=3)
    for i in range(3):
        ok, _ = rg.can_trade(_ist(29, 9, 30) + timedelta(minutes=i * 20))
        assert ok is True
        rg.record_trade_entry(_ist(29, 9, 30) + timedelta(minutes=i * 20))
    ok, reason = rg.can_trade(_ist(29, 11, 0))
    assert ok is False and "MAX TRADES/DAY HIT" in reason


def test_sl_cooldown_blocks_then_clears():
    rg = RiskGuard(sl_cooldown_minutes=15, max_consec_losses=3)
    t = _ist(29, 10, 0)
    rg.record_trade_pnl(-500.0, dt=t, exit_reason="STOP_LOSS")
    ok, reason = rg.can_trade(t + timedelta(minutes=10))
    assert ok is False and "SL COOLDOWN" in reason
    ok, reason = rg.can_trade(t + timedelta(minutes=15))
    assert ok is True and reason == "OK"


def test_max_consec_losses_and_win_reset():
    rg = RiskGuard(max_consec_losses=2, sl_cooldown_minutes=0)
    rg.record_trade_pnl(-400.0, dt=_ist(29, 9, 30), exit_reason="STOP_LOSS")
    assert rg.can_trade(_ist(29, 9, 35))[0] is True
    rg.record_trade_pnl(600.0, dt=_ist(29, 9, 45), exit_reason="TARGET")
    assert rg.consec_losses == 0
    rg.record_trade_pnl(-400.0, dt=_ist(29, 10, 0), exit_reason="STOP_LOSS")
    rg.record_trade_pnl(-400.0, dt=_ist(29, 10, 20), exit_reason="STOP_LOSS")
    ok, reason = rg.can_trade(_ist(29, 10, 30))
    assert ok is False and "MAX CONSEC LOSSES HIT" in reason


def test_kill_switch_with_charges():
    rg = RiskGuard(max_daily_loss=3000.0, max_consec_losses=5, sl_cooldown_minutes=0)
    rg.record_trade_pnl(-1500.0, buy_value=10000, sell_value=8500, dt=_ist(29, 10, 0))
    rg.record_trade_pnl(-1500.0, buy_value=10000, sell_value=8500, dt=_ist(29, 10, 30))
    ok, reason = rg.can_trade(_ist(29, 10, 45))
    assert ok is False and "KILL SWITCH HIT" in reason


def test_entry_cutoff_and_square_off_and_naive_dt():
    rg = RiskGuard(entry_cutoff_hour=14, entry_cutoff_minute=45, square_off_hour=15, square_off_minute=15)
    assert rg.can_trade(_ist(29, 14, 44))[0] is True
    ok, reason = rg.can_trade(datetime(2026, 12, 29, 14, 45))  # naive IST
    assert ok is False and "ENTRY CUTOFF" in reason
    assert rg.can_trade(_ist(29, 14, 45), check_entry_cutoff=False)[0] is True
    ok, reason = rg.can_trade(_ist(29, 15, 15), check_entry_cutoff=False)
    assert ok is False and "AUTO SQUARE-OFF TIME" in reason


def test_day_rollover_resets_all_counters():
    rg = RiskGuard(max_daily_loss=1000.0, max_trades_per_day=3, max_consec_losses=2)
    for m in (30, 40, 50):
        rg.record_trade_entry(_ist(29, 9, m))
    rg.record_trade_pnl(-1200.0, dt=_ist(29, 10, 0), exit_reason="STOP_LOSS")
    assert rg.can_trade(_ist(29, 11, 0))[0] is False
    ok, reason = rg.can_trade(_ist(30, 9, 20))
    assert ok is True and reason == "OK"
    assert rg.trades_today == 0 and rg.consec_losses == 0 and rg.realized_pnl == 0.0 and rg.killed is False


def test_apply_macro_sizing(tmp_path, monkeypatch):
    state_file = tmp_path / "macro_state.json"
    state_file.write_text(json.dumps({"regime": "CAUTIOUS", "size_multiplier": 0.75, "risk_score": 35, "flags": []}))
    monkeypatch.setattr(rg_mod, "MACRO_STATE_PATH", str(state_file))
    lots, macro = rg_mod.apply_macro_sizing(4)
    assert lots == 3 and macro["regime"] == "CAUTIOUS"
