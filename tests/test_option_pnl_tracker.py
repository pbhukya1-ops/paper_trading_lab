import csv
from option_pnl_tracker import CLOSE_EVENTS, OptionPnLTracker, OptionTrackerLogger

OPT = {"trading_symbol": "NIFTY27JAN24000CE", "strike_price": 24000, "expiry_date": "2027-01-27", "lot_size": 75}

def _mk(tmp_path, ltps, fail_idx=None):
    calls = {"i": 0}
    def get_ltp(api, opt):
        i = calls["i"]; calls["i"] += 1
        if fail_idx == i: raise RuntimeError("api down")
        return ltps[i]
    return OptionPnLTracker(tmp_path / "t.csv", tmp_path / "s.json", lots=1, load_df_fn=lambda a: None, find_opt_fn=lambda df, spot_price, option_type: OPT, get_ltp_fn=get_ltp)

def _rows(p):
    return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []

def test_open_and_close_sl_and_exit_close(tmp_path):
    assert "EXIT_CLOSE" in CLOSE_EVENTS and "EOD_CARRY_HOLD" not in CLOSE_EVENTS
    for ev in ("SL_HIT", "EXIT_CLOSE"):
        sub = tmp_path / ev
        tr = _mk(sub, [100.0, 120.0])
        tr.handle_event({"event": "OPENED", "side": "BUY", "entry_price": 24010.0, "qty": 1, "candle_ts": "2026-12-30T10:00:00"}, object())
        row = tr.handle_event({"event": ev, "exit_price": 24070.0, "pnl": 60.0}, object())
        assert row["status"] == "OK" and row["entry_fill"] == 101.5 and row["exit_fill"] == 118.5
        assert row["gross_pnl"] == 1500.0 and row["fees"] > 0 and row["net_pnl"] == round(1275.0 - row["fees"], 2)
        assert not (sub / "s.json").exists() and len(_rows(sub / "t.csv")) == 1

def test_carry_hold_keeps_state_and_missing_exit_ltp(tmp_path):
    tr = _mk(tmp_path, [100.0, 110.0], fail_idx=1)
    tr.handle_event({"event": "OPENED", "side": "SELL", "entry_price": 24000.0, "candle_ts": "c1"}, object())
    assert tr.handle_event({"event": "EOD_CARRY_HOLD", "exit_price": 23980.0}, object()) is None
    assert (tmp_path / "s.json").exists() and _rows(tmp_path / "t.csv") == []
    row = tr.handle_event({"event": "TP_HIT", "exit_price": 23940.0, "pnl": 60.0}, object())
    assert row["status"] == "MISSING_EXIT_LTP" and not (tmp_path / "s.json").exists()

def test_logger_wrapper_delegates_and_swallows_errors():
    seen = []
    class Inner:
        last_side = "SELL"
        def log_event(self, **kw): seen.append(kw); return "ok"
    class Boom:
        def handle_event(self, kw, api): raise RuntimeError("boom")
    w = OptionTrackerLogger(Inner(), Boom(), lambda: None)
    assert w.last_side == "SELL" and w.log_event(event="OPENED", side="SELL") == "ok" and seen[0]["event"] == "OPENED"
