import os
from strategies.protective_put import check_protective_put
from strategies.ratio_backspread import check_ratio_backspread
from strategies.calendar_spread import check_calendar_spread
from strategies.mtf_filter import (
    get_15m_trend,
    get_mtf_snapshot as _get_mtf_snapshot,
    format_mtf_label as _format_mtf_label,
    check_mtf_gate as _check_mtf_gate,
)
from risk_guard import (
    apply_macro_sizing as _apply_macro_sizing,
    get_macro_state as _get_macro_state,
)
_MTF_MODE = os.getenv("MTF_MODE", "adaptive").strip().lower()
_USE_STRATEGY_SLTP = os.getenv("USE_STRATEGY_SLTP", "1") == "1"
from strategies.supertrend_adx import check_supertrend_adx
from strategies.cpr_breakout import check_cpr_breakout
from strategies.iron_condor import check_iron_condor
from strategies.pdh_pdl_breakout import check_pdh_pdl_breakout
from strategies.orb_breakout import check_orb_breakout
from strategies.vwap_ema9 import check_vwap_ema9
from strategies.debit_spreads import check_debit_spread
from strategies.rsi_mean_reversion import check_rsi_mean_reversion
# --- AUTO RISK GUARD & TELEGRAM ---
from risk_guard import RiskGuard as _RiskGuard
from telegram_alerts import send_telegram_alert as _tg_alert
_RISK_GUARD = _RiskGuard(max_daily_loss=3000.0, square_off_hour=15, square_off_minute=15)
# --- END AUTO RISK GUARD & TELEGRAM ---

# --- AUTO HOLIDAY CHECK ---
from market_holidays import is_market_open_day as _is_market_open_day
_m_open, _m_reason = _is_market_open_day()
if not _m_open:
    print(f"[HOLIDAY] Market closed today: {_m_reason}. Exiting.")
    raise SystemExit(0)
# --- END AUTO HOLIDAY CHECK ---


# --- AUTO OPTIONS SIGNAL LOGGER ---
def _log_option_signal(api_client, candle, side):
    try:
        import csv, os
        from datetime import datetime
        from options_helper import load_instruments_daily, find_atm_option, get_option_ltp

        spot = float(candle.get("close", 0.0) if isinstance(candle, dict) else getattr(candle, "close", 0.0))
        if spot <= 0:
            return
        opt_type = "CE" if side == "BUY" else "PE"
        df = load_instruments_daily(api_client)
        opt = find_atm_option(df, spot_price=spot, option_type=opt_type)
        if not opt:
            return
        ltp = get_option_ltp(api_client, opt)
        if not ltp or float(ltp) <= 0:
            send_telegram_alert(f"⚠️ SKIPPED: Invalid option LTP={ltp} for {opt.get('trading_symbol', 'OPT')}")
            return
        _can_ok, _can_reason = _RISK_GUARD.can_trade()
        if not _can_ok:
            print(f"[RISK BLOCK] {_can_reason}")
            _tg_alert(f"⚠️ paper_trading_lab BLOCKED: {_can_reason}")
            return
        print(f"[OPT] {side} -> {opt['trading_symbol']} | strike={opt['strike_price']} | lot={opt['lot_size']} | LTP={ltp}")
        _tg_alert(f"📈 {side} {opt['trading_symbol']} | Strike={opt['strike_price']} | LTP={ltp}")

        os.makedirs("logs", exist_ok=True)
        log_path = os.path.join("logs", "options_signals_log.csv")
        write_header = not os.path.exists(log_path)
        with open(log_path, "a", newline="") as cf:
            w = csv.writer(cf)
            if write_header:
                w.writerow(["ts", "side", "spot", "option_type", "trading_symbol", "strike_price", "expiry_date", "lot_size", "ltp"])
            w.writerow([
                datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                side, spot, opt_type, opt["trading_symbol"],
                opt["strike_price"], opt["expiry_date"], opt["lot_size"], ltp
            ])
    except Exception as _opt_exc:
        print(f"[OPT] log skip: {_opt_exc}")
# --- END AUTO OPTIONS SIGNAL LOGGER ---

import csv
from datetime import datetime as _dt

DEFAULT_CSV_PATH = "/data/data/com.termux/files/home/paper_trading_lab/data/nifty_5m_sample.csv"

def _parse_ts(val):
    if isinstance(val, _dt):
        return val
    s = str(val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return _dt.strptime(s, fmt)
        except ValueError:
            pass
    return _dt.fromisoformat(s)

def _load_candles_from_csv(csv_path: str, interval_label: str = "5m"):
    out = []
    with open(csv_path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.append({
                "symbol": "NSE-NIFTY",
                "interval": interval_label,
                "timestamp": _parse_ts(r["timestamp"]),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
            })
    return out

import os
import pathlib
import sys
import time
from datetime import time as dt_time

import pandas as pd

sys.path.insert(0, "/data/data/com.termux/files/home/paper_trading_lab")

from growwapi import GrowwAPI
from growwapi.groww.exceptions import GrowwAPIAuthenticationException
from app.paper_engine import PaperEngine
from brokers.groww_feed import fetch_groww_historical_candles, poll_live_candles
from brokers.token_manager import resolve_groww_token
from brokers.trade_logger import TradeLogger
from brokers.tuned_bridge import TunedPaperBridge
from strategies import get_strategy
from eod_carry import evaluate_eod_carry
# --- Auto-integrated safety guards ---
from ltp_guard import get_valid_ltp, send_telegram_alert
from net_guard import NetworkBackoff, StaleDataMonitor
_net_backoff = NetworkBackoff(schedule=(5, 10, 30, 60))
_stale_monitor = StaleDataMonitor(stale_minutes=10)
# -------------------------------------

ENV_PATH = "/data/data/com.termux/files/home/paper_trading_lab/.env"


def load_env(path: str) -> dict:
    env = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


env = load_env(ENV_PATH)
token = resolve_groww_token(env=env, env_path=ENV_PATH, force_refresh=False)

def _load_env_file(path_str):
    ep = pathlib.Path(path_str)
    if not ep.exists():
        return
    for ln in ep.read_text(encoding='utf-8', errors='ignore').splitlines():
        s = ln.strip()
        if not s or s.startswith('#') or '=' not in s:
            continue
        k, v = s.split('=', 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

_load_env_file(str(pathlib.Path(__file__).resolve().parent / ".env"))
lot_size = int(os.getenv("LOT_SIZE", "1"))
stop_offset = float(os.getenv("STOP_OFFSET", "25.0"))
target_offset = float(os.getenv("TARGET_OFFSET", "25.0"))
max_trades_per_day = int(os.getenv("MAX_TRADES_PER_DAY", "3"))
max_daily_loss = float(os.getenv("MAX_DAILY_LOSS", "3000.0"))
entry_start = os.getenv("ENTRY_START", "09:30")
entry_end = os.getenv("ENTRY_END", "13:30")
live_mode = os.getenv("LIVE_MODE", "0") == "1"
log_path = os.getenv("TRADE_LOG_PATH", "/data/data/com.termux/files/home/paper_trading_lab/logs/trades_log.csv")
max_poll_cycles = int(os.getenv("POLL_MAX_CYCLES", "60"))
def compute_adaptive_params(candles, base_sl=25.0, base_tp=25.0):
    """Adjust EMA regime & SL/TP dynamically from recent candle volatility."""
    if not candles or len(candles) < 6:
        return "EMA(5/13)", base_sl, base_tp, "DEFAULT"
    ranges = []
    for c in candles[-10:]:
        try:
            h = float(c.get("high", c.get("h", 0)))
            l = float(c.get("low", c.get("l", 0)))
            if h >= l and h > 0:
                ranges.append(h - l)
        except Exception:
            pass
    if not ranges:
        return "EMA(5/13)", base_sl, base_tp, "DEFAULT"
    avg_rng = sum(ranges) / len(ranges)
    # High momentum / trending -> faster EMA(5/13) & wider TP
    if avg_rng >= 18.0:
        return "EMA(5/13)", round(max(15.0, min(35.0, avg_rng * 1.1)), 1), round(max(25.0, min(60.0, avg_rng * 1.8)), 1), "TRENDING"
    # Sideways / choppy -> slower EMA(9/21) & tighter SL/TP
    return "EMA(9/21)", round(max(12.0, min(25.0, avg_rng * 1.0)), 1), round(max(18.0, min(40.0, avg_rng * 1.5)), 1), "CHOPPY"

active_strategy = get_strategy()
print(f"[STRATEGY] active={active_strategy.name} style={active_strategy.style} sl={stop_offset} tp={target_offset} live_mode={int(live_mode)}")

logger = TradeLogger(csv_path=log_path, mode="live" if live_mode else "poller_test")

csv_override = os.getenv("CANDLES_CSV", "").strip()
api = GrowwAPI(token)
if csv_override and os.path.exists(csv_override):
    print(f"[CSV] Using CANDLES_CSV={csv_override} for startup/simulation")
    recent = _load_candles_from_csv(csv_override, interval_label="5m")
else:
    try:
        recent = fetch_groww_historical_candles(api=api, groww_symbol="NSE-NIFTY", days=2, interval_label="5m")
    except GrowwAPIAuthenticationException:
        print("[AUTH] Token expired/invalid on startup. Refreshing via TOTP & updating .env...")
        env = load_env(ENV_PATH)
        token = resolve_groww_token(env=env, env_path=ENV_PATH, force_refresh=True)
        api = GrowwAPI(token)
        try:
            recent = fetch_groww_historical_candles(api=api, groww_symbol="NSE-NIFTY", days=2, interval_label="5m")
        except Exception as _exc:
            if os.path.exists(DEFAULT_CSV_PATH):
                print(f"[WARN] Historical API failed ({_exc}). Falling back to {DEFAULT_CSV_PATH}")
                recent = _load_candles_from_csv(DEFAULT_CSV_PATH, interval_label="5m")
            else:
                raise
    except Exception as _exc:
        if os.path.exists(DEFAULT_CSV_PATH):
            print(f"[WARN] Historical API failed ({_exc}). Falling back to {DEFAULT_CSV_PATH}")
            recent = _load_candles_from_csv(DEFAULT_CSV_PATH, interval_label="5m")
        else:
            raise

if not recent:
    raise RuntimeError("ప్రస్తుత క్యాండిల్ సమాచారం అందలేదు.")

engine = PaperEngine()
_base_lot_size = lot_size
lot_size, _macro_info = _apply_macro_sizing(_base_lot_size, min_lots=1)
_OPTION_TRACK = os.getenv("OPTION_TRACK", "1") == "1"
if _OPTION_TRACK:
    from option_pnl_tracker import OptionPnLTracker, OptionTrackerLogger
    _opt_tracker = OptionPnLTracker()
    logger = OptionTrackerLogger(inner=logger, tracker=_opt_tracker, api_getter=lambda: api)
    print(f"[OPT-TRACK] enabled=1 lots={_opt_tracker.lots} slip={_opt_tracker.cost_model.config.slippage_points} csv={_opt_tracker.csv_path}")
bridge = TunedPaperBridge(
    engine=engine,
    lot_size=lot_size,
    capital_fraction=0.5,
    stop_offset=stop_offset,
    target_offset=target_offset,
    logger=logger,
    max_trades_per_day=max_trades_per_day,
    max_daily_loss=max_daily_loss,
    entry_start=entry_start,
    entry_end=entry_end,
)
bridge.prev_candle = recent[-1]
bridge.recent_candles = list(recent[-200:])  # filters need history from the first candle
bridge.max_consec_losses = int(os.getenv("MAX_CONSEC_LOSSES", "2"))
bridge.sl_cooldown_minutes = int(os.getenv("SL_COOLDOWN_MINUTES", "15"))
print(f"[QUALITY] MTF_MODE={_MTF_MODE} | csl={bridge.max_consec_losses} | sl_cd={bridge.sl_cooldown_minutes}m | macro={_macro_info['regime']} x{_macro_info['size_multiplier']} | lots={_base_lot_size}->{lot_size} | strat_sltp={int(_USE_STRATEGY_SLTP)}")

last_c = None
current_token = token
_history = list(recent)  # one history for the whole session
_EXTRA_ALERTS = os.getenv("EXTRA_ALERTS", "0") == "1"
_poll_sec = max(5, int(os.getenv("POLL_INTERVAL_SEC", "15")))

try:
    if live_mode:
        first_cycle = True
        from datetime import datetime
        from zoneinfo import ZoneInfo
        ist_tz = ZoneInfo("Asia/Kolkata")
        while True:
            _stale_monitor.check()
            now_ist = datetime.now(ist_tz)
            if now_ist.hour > 15 or (now_ist.hour == 15 and now_ist.minute >= 31):
                print(f"[{now_ist.strftime('%H:%M:%S')}] Market closed for the day. Exiting.")
                break
            env = load_env(ENV_PATH)
            latest_token = resolve_groww_token(env=env, env_path=ENV_PATH, force_refresh=False)
            if latest_token and latest_token != current_token:
                current_token = latest_token
                api = GrowwAPI(current_token)
                print("[AUTH] Reloaded updated GROWW_ACCESS_TOKEN from .env")
            try:
                def _on_candle_with_strategy(candle):
                    global last_c
                    last_c = candle
                    _stale_monitor.mark_candle()
                    _history.append(candle)
                    df = pd.DataFrame(_history[-300:]) if _EXTRA_ALERTS else None
                    if len(_history) >= 6:
                        _sig = active_strategy.evaluate(_history[-120:])
                        _mtf_snap = _get_mtf_snapshot(_history[-300:])
                        _mtf_15m = _format_mtf_label(_mtf_snap)
                        print(f"[SIG] {active_strategy.name}: {_sig.action} ({_sig.reason})")
                        try:
                            _mtf_15m = _format_mtf_label(_mtf_snap)
                            _rsi_sig = check_rsi_mean_reversion(df)
                            if _rsi_sig.action != "HOLD":
                                print(f"[RSI_MR] {_rsi_sig.action} | RSI={_rsi_sig.rsi} | {_rsi_sig.reason}")
                                if _check_mtf_gate(getattr(_rsi_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_rsi_sig")[0]:
                                    _tg_alert(f"📊 RSI Mean Reversion (PAPER)\nAction: {_rsi_sig.action}\nRSI: {_rsi_sig.rsi}\nReason: {_rsi_sig.reason}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _orb_sig = check_orb_breakout(df)
                            if _orb_sig.action != "HOLD":
                                print(f"[ORB] {_orb_sig.action} | {_orb_sig.reason}")
                                if _check_mtf_gate(getattr(_orb_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_orb_sig")[0]:
                                    _tg_alert(f"🚀 ORB 15m (PAPER)\nAction: {_orb_sig.action}\nRange: {_orb_sig.range_low}-{_orb_sig.range_high}\nClose: {_orb_sig.close}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _vw_sig = check_vwap_ema9(df)
                            if _vw_sig.action != "HOLD":
                                print(f"[VWAP_EMA9] {_vw_sig.action} | {_vw_sig.reason}")
                                if _check_mtf_gate(getattr(_vw_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_vw_sig")[0]:
                                    _tg_alert(f"📈 VWAP+9EMA (PAPER)\nAction: {_vw_sig.action}\nClose: {_vw_sig.close} | VWAP: {_vw_sig.vwap} | EMA9: {_vw_sig.ema9}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _ds_sig = check_debit_spread(df)
                            if _ds_sig.action != "HOLD":
                                print(f"[DEBIT_SPREAD] {_ds_sig.action} | ATM={_ds_sig.atm_strike}")
                                if _check_mtf_gate(getattr(_ds_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_ds_sig")[0]:
                                    _tg_alert(f"🎯 Debit Spread (PAPER)\nAction: {_ds_sig.action}\nATM: {_ds_sig.atm_strike}\nLegs: {_ds_sig.legs}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _st_sig = check_supertrend_adx(df)
                            if _st_sig.action != "HOLD":
                                print(f"[ST_ADX] {_st_sig.action} | ADX={_st_sig.adx} | {_st_sig.reason}")
                                if _check_mtf_gate(getattr(_st_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_st_sig")[0]:
                                    _tg_alert(f"🔥 Supertrend+ADX (PAPER)\nAction: {_st_sig.action}\nADX: {_st_sig.adx} | Close: {_st_sig.close}\nReason: {_st_sig.reason}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _cpr_sig = check_cpr_breakout(df)
                            if _cpr_sig.action != "HOLD":
                                print(f"[CPR] {_cpr_sig.action} | Type={_cpr_sig.cpr_type} | {_cpr_sig.reason}")
                                if _check_mtf_gate(getattr(_cpr_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_cpr_sig")[0]:
                                    _tg_alert(f"📌 CPR Breakout (PAPER)\nAction: {_cpr_sig.action}\nType: {_cpr_sig.cpr_type} | TC: {_cpr_sig.tc} | BC: {_cpr_sig.bc}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _ic_sig = check_iron_condor(df)
                            if _ic_sig.action != "HOLD":
                                print(f"[IRON_CONDOR] {_ic_sig.action} | ATM={_ic_sig.atm_strike}")
                                if _check_mtf_gate(getattr(_ic_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_ic_sig")[0]:
                                    _tg_alert(f"🦅 Iron Condor (PAPER)\nATM: {_ic_sig.atm_strike}\nLegs: {_ic_sig.legs}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _pdh_sig = check_pdh_pdl_breakout(df)
                            if _pdh_sig.action != "HOLD":
                                print(f"[PDH_PDL] {_pdh_sig.action} | {_pdh_sig.reason}")
                                if _check_mtf_gate(getattr(_pdh_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_pdh_sig")[0]:
                                    _tg_alert(f"📊 PDH/PDL Breakout (PAPER)\nAction: {_pdh_sig.action}\nPDH: {_pdh_sig.pdh} | PDL: {_pdh_sig.pdl} | Close: {_pdh_sig.close}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _pp_sig = check_protective_put(df)
                            if _pp_sig.action != "HOLD":
                                print(f"[PROTECTIVE_PUT] {_pp_sig.action} | Hedge={_pp_sig.hedge_strike}")
                                if _check_mtf_gate(getattr(_pp_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_pp_sig")[0]:
                                    _tg_alert(f"🛡️ Protective Put (PAPER)\nATM: {_pp_sig.atm_strike} | Hedge PE: {_pp_sig.hedge_strike}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _rb_sig = check_ratio_backspread(df)
                            if _rb_sig.action != "HOLD":
                                print(f"[RATIO_BS] {_rb_sig.action} | ATM={_rb_sig.atm_strike}")
                                if _check_mtf_gate(getattr(_rb_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_rb_sig")[0]:
                                    _tg_alert(f"⚡ Ratio Backspread (PAPER)\nAction: {_rb_sig.action}\nATM: {_rb_sig.atm_strike}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                        try:
                            _cs_sig = check_calendar_spread(df)
                            if _cs_sig.action != "HOLD":
                                print(f"[CALENDAR] {_cs_sig.action} | ATM={_cs_sig.atm_strike}")
                                if _check_mtf_gate(getattr(_cs_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_cs_sig")[0]:
                                    _tg_alert(f"📅 Calendar Spread (PAPER)\nAction: {_cs_sig.action}\nATM: {_cs_sig.atm_strike}\n15m Trend: {_mtf_15m}")
                        except Exception:
                            pass
                    _raw_action = getattr(_sig, "action", None) if "_sig" in locals() else None
                    _sig_side = _raw_action.strip().upper() if isinstance(_raw_action, str) and _raw_action.strip().upper() in ("BUY", "SELL") else None
                    _has_pos = any((_v is not None and not callable(_v)) for _v in (getattr(engine, _a, None) for _a in ("current_position", "position"))) or (getattr(bridge, "active_entry", None) is not None)
                    if _sig_side is None:
                        return bridge.handle_candle(candle, signal_side=None)
                    if not _has_pos:
                        _mtf_ok, _mtf_reason = _check_mtf_gate(_sig_side, _mtf_snap, mode=_MTF_MODE, strategy_name=active_strategy.name)
                        if not _mtf_ok:
                            print(f"[MTF BLOCK] {_mtf_reason} | {_mtf_15m}")
                            return bridge.handle_candle(candle, signal_side=None)
                    if not _has_pos:
                        _can_ok, _can_reason = _RISK_GUARD.can_trade()
                        if not _can_ok:
                            print(f"[RISK BLOCK] {_can_reason}")
                            _tg_alert(f"⚠️ paper_trading_lab BLOCKED: {_can_reason}")
                            return bridge.handle_candle(candle, signal_side=None)
                    _log_option_signal(api, candle, _sig_side)
                    _sig_sl = getattr(_sig, "sl_points", None) if (_USE_STRATEGY_SLTP and "_sig" in locals()) else None
                    _sig_tp = getattr(_sig, "tp_points", None) if (_USE_STRATEGY_SLTP and "_sig" in locals()) else None
                    return bridge.handle_candle(candle, signal_side=_sig_side, sl_offset=_sig_sl, tp_offset=_sig_tp)
                poll_live_candles(
                    api=api,
                    on_candle=_on_candle_with_strategy,
                    groww_symbol="NSE-NIFTY",
                    interval_label="5m",
                    poll_interval_sec=30,
                    lookback_days=2,
                    only_market_hours=True,
                    max_cycles=max_poll_cycles,
                    seed_latest=False,
                    after_ts=_history[-1]["timestamp"],  # never replay old candles
                )
                first_cycle = False
                time.sleep(30)
            except GrowwAPIAuthenticationException:
                print("[AUTH] Token expired during live loop. Refreshing via TOTP...")
                try:
                    env = load_env(ENV_PATH)
                    refreshed = resolve_groww_token(env=env, env_path=ENV_PATH, force_refresh=True)
                    if refreshed:
                        current_token = refreshed
                        api = GrowwAPI(current_token)
                        print("[AUTH] Updated GROWW_ACCESS_TOKEN in .env and reconnected.")
                except Exception as exc:
                    _net_backoff.wait_next(str(exc))
                    print(f"[AUTH] Auto-refresh failed ({exc}). Waiting 30s...")
                    time.sleep(30)
    else:
        def _on_candle_with_strategy(candle):
            global last_c
            last_c = candle
            _history.append(candle)
            df = pd.DataFrame(_history[-300:]) if _EXTRA_ALERTS else None
            if len(_history) >= 6:
                _sig = active_strategy.evaluate(_history[-120:])
                _mtf_snap = _get_mtf_snapshot(_history[-300:])
                _mtf_15m = _format_mtf_label(_mtf_snap)
                print(f"[SIG] {active_strategy.name}: {_sig.action} ({_sig.reason})")
                try:
                    _rsi_sig = check_rsi_mean_reversion(df)
                    if _rsi_sig.action != "HOLD":
                        print(f"[RSI_MR] {_rsi_sig.action} | RSI={_rsi_sig.rsi} | {_rsi_sig.reason}")
                        if _check_mtf_gate(getattr(_rsi_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_rsi_sig")[0]:
                            _tg_alert(f"📊 RSI Mean Reversion (PAPER)\nAction: {_rsi_sig.action}\nRSI: {_rsi_sig.rsi}\nReason: {_rsi_sig.reason}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _orb_sig = check_orb_breakout(df)
                    if _orb_sig.action != "HOLD":
                        print(f"[ORB] {_orb_sig.action} | {_orb_sig.reason}")
                        if _check_mtf_gate(getattr(_orb_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_orb_sig")[0]:
                            _tg_alert(f"🚀 ORB 15m (PAPER)\nAction: {_orb_sig.action}\nRange: {_orb_sig.range_low}-{_orb_sig.range_high}\nClose: {_orb_sig.close}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _vw_sig = check_vwap_ema9(df)
                    if _vw_sig.action != "HOLD":
                        print(f"[VWAP_EMA9] {_vw_sig.action} | {_vw_sig.reason}")
                        if _check_mtf_gate(getattr(_vw_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_vw_sig")[0]:
                            _tg_alert(f"📈 VWAP+9EMA (PAPER)\nAction: {_vw_sig.action}\nClose: {_vw_sig.close} | VWAP: {_vw_sig.vwap} | EMA9: {_vw_sig.ema9}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _ds_sig = check_debit_spread(df)
                    if _ds_sig.action != "HOLD":
                        print(f"[DEBIT_SPREAD] {_ds_sig.action} | ATM={_ds_sig.atm_strike}")
                        if _check_mtf_gate(getattr(_ds_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_ds_sig")[0]:
                            _tg_alert(f"🎯 Debit Spread (PAPER)\nAction: {_ds_sig.action}\nATM: {_ds_sig.atm_strike}\nLegs: {_ds_sig.legs}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _st_sig = check_supertrend_adx(df)
                    if _st_sig.action != "HOLD":
                        print(f"[ST_ADX] {_st_sig.action} | ADX={_st_sig.adx} | {_st_sig.reason}")
                        if _check_mtf_gate(getattr(_st_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_st_sig")[0]:
                            _tg_alert(f"🔥 Supertrend+ADX (PAPER)\nAction: {_st_sig.action}\nADX: {_st_sig.adx} | Close: {_st_sig.close}\nReason: {_st_sig.reason}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _cpr_sig = check_cpr_breakout(df)
                    if _cpr_sig.action != "HOLD":
                        print(f"[CPR] {_cpr_sig.action} | Type={_cpr_sig.cpr_type} | {_cpr_sig.reason}")
                        if _check_mtf_gate(getattr(_cpr_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_cpr_sig")[0]:
                            _tg_alert(f"📌 CPR Breakout (PAPER)\nAction: {_cpr_sig.action}\nType: {_cpr_sig.cpr_type} | TC: {_cpr_sig.tc} | BC: {_cpr_sig.bc}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _ic_sig = check_iron_condor(df)
                    if _ic_sig.action != "HOLD":
                        print(f"[IRON_CONDOR] {_ic_sig.action} | ATM={_ic_sig.atm_strike}")
                        if _check_mtf_gate(getattr(_ic_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_ic_sig")[0]:
                            _tg_alert(f"🦅 Iron Condor (PAPER)\nATM: {_ic_sig.atm_strike}\nLegs: {_ic_sig.legs}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _pdh_sig = check_pdh_pdl_breakout(df)
                    if _pdh_sig.action != "HOLD":
                        print(f"[PDH_PDL] {_pdh_sig.action} | {_pdh_sig.reason}")
                        if _check_mtf_gate(getattr(_pdh_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_pdh_sig")[0]:
                            _tg_alert(f"📊 PDH/PDL Breakout (PAPER)\nAction: {_pdh_sig.action}\nPDH: {_pdh_sig.pdh} | PDL: {_pdh_sig.pdl} | Close: {_pdh_sig.close}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _pp_sig = check_protective_put(df)
                    if _pp_sig.action != "HOLD":
                        print(f"[PROTECTIVE_PUT] {_pp_sig.action} | Hedge={_pp_sig.hedge_strike}")
                        if _check_mtf_gate(getattr(_pp_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_pp_sig")[0]:
                            _tg_alert(f"🛡️ Protective Put (PAPER)\nATM: {_pp_sig.atm_strike} | Hedge PE: {_pp_sig.hedge_strike}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _rb_sig = check_ratio_backspread(df)
                    if _rb_sig.action != "HOLD":
                        print(f"[RATIO_BS] {_rb_sig.action} | ATM={_rb_sig.atm_strike}")
                        if _check_mtf_gate(getattr(_rb_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_rb_sig")[0]:
                            _tg_alert(f"⚡ Ratio Backspread (PAPER)\nAction: {_rb_sig.action}\nATM: {_rb_sig.atm_strike}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
                try:
                    _cs_sig = check_calendar_spread(df)
                    if _cs_sig.action != "HOLD":
                        print(f"[CALENDAR] {_cs_sig.action} | ATM={_cs_sig.atm_strike}")
                        if _check_mtf_gate(getattr(_cs_sig, "action", "HOLD"), _mtf_snap, mode=_MTF_MODE, strategy_name="_cs_sig")[0]:
                            _tg_alert(f"📅 Calendar Spread (PAPER)\nAction: {_cs_sig.action}\nATM: {_cs_sig.atm_strike}\n15m Trend: {_mtf_15m}")
                except Exception:
                    pass
            _raw_action = getattr(_sig, "action", None) if "_sig" in locals() else None
            _sig_side = _raw_action.strip().upper() if isinstance(_raw_action, str) and _raw_action.strip().upper() in ("BUY", "SELL") else None
            _has_pos = any((_v is not None and not callable(_v)) for _v in (getattr(engine, _a, None) for _a in ("current_position", "position"))) or (getattr(bridge, "active_entry", None) is not None)
            if _sig_side is None:
                return bridge.handle_candle(candle, signal_side=None)
            if not _has_pos:
                _mtf_ok, _mtf_reason = _check_mtf_gate(_sig_side, _mtf_snap, mode=_MTF_MODE, strategy_name=active_strategy.name)
                if not _mtf_ok:
                    print(f"[MTF BLOCK] {_mtf_reason} | {_mtf_15m}")
                    return bridge.handle_candle(candle, signal_side=None)
            if not _has_pos:
                _can_ok, _can_reason = _RISK_GUARD.can_trade()
                if not _can_ok:
                    print(f"[RISK BLOCK] {_can_reason}")
                    _tg_alert(f"⚠️ paper_trading_lab BLOCKED: {_can_reason}")
                    return bridge.handle_candle(candle, signal_side=None)
            _log_option_signal(api, candle, _sig_side)
            _sig_sl = getattr(_sig, "sl_points", None) if (_USE_STRATEGY_SLTP and "_sig" in locals()) else None
            _sig_tp = getattr(_sig, "tp_points", None) if (_USE_STRATEGY_SLTP and "_sig" in locals()) else None
            return bridge.handle_candle(candle, signal_side=_sig_side, sl_offset=_sig_sl, tp_offset=_sig_tp)
        poll_live_candles(
            api=api,
            on_candle=_on_candle_with_strategy,
            groww_symbol="NSE-NIFTY",
            interval_label="5m",
            poll_interval_sec=_poll_sec,
            stop_after=dt_time(15, 32),
            lookback_days=2,
            only_market_hours=False,
            max_cycles=max_poll_cycles,
            seed_latest=True,
        )
except KeyboardInterrupt:
    print("\nStopping live poller...")
finally:
    has_pos = any((_v is not None and not callable(_v)) for _v in (getattr(engine, a, None) for a in ("current_position", "position"))) or (getattr(bridge, "active_entry", None) is not None)
    if has_pos and last_c is not None:
        ts_raw = str(last_c.get("timestamp", ""))
        trade_date = ts_raw[:10]
        hhmm = ts_raw[11:16] if len(ts_raw) >= 16 else ""
        eod_time = os.getenv("EOD_FLATTEN_TIME", "15:18")
        open_lots = max(1, int(getattr(bridge, "active_qty", 1) or 1))
        snap = getattr(engine, "account_snapshot", None) or {}
        if isinstance(snap, dict) and snap.get("realized_pnl") is not None:
            day_pnl = float(snap["realized_pnl"])
        elif getattr(engine, "_trade_history", None):
            day_pnl = sum(float(getattr(t, "realized_pnl", 0.0) or 0.0) for t in engine._trade_history)
        else:
            day_pnl = 0.0
        _dir = -1.0 if getattr(bridge, "active_side", "BUY") == "SELL" else 1.0
        unrealized_pnl = _dir * float(last_c.get("close", 0.0) - (getattr(bridge, "active_entry", 0.0) or 0.0))
        decision = evaluate_eod_carry(
            trade_date=trade_date,
            open_lots=open_lots,
            day_pnl=day_pnl,
            unrealized_pnl=unrealized_pnl,
        ) if hhmm >= eod_time else None
        if decision and decision.allow_carry and decision.flatten_lots == 0:
            logger.log_event(
                event="EOD_CARRY_HOLD",
                symbol=last_c.get("symbol", "NSE-NIFTY"),
                side=(getattr(bridge, "last_side", None) or getattr(bridge, "active_side", None) or getattr(logger, "last_side", None) or "SELL"),
                qty=open_lots,
                entry_price=bridge.active_entry,
                exit_price=last_c["close"],
                pnl=0.0,
                candle_ts=last_c["timestamp"],
                snapshot=engine.account_snapshot,
            )
            trade = None
        else:
            try:
                trade = engine.close_position(exit_price=last_c["close"], exit_time=last_c["timestamp"])
            except ValueError:
                trade = None
        pnl = getattr(trade, "realized_pnl", None)
        _fb_entry = getattr(bridge, "active_entry", None)
        _fb_qty = max(1, int(getattr(bridge, "active_qty", 1) or 1))
        _fb_side = (getattr(bridge, "last_side", None) or getattr(bridge, "active_side", None) or getattr(logger, "last_side", None) or "SELL").upper()
        _csv_path = pathlib.Path(globals().get("log_path", "logs/trades_log.csv"))
        if _fb_entry is None and _csv_path.exists():
            try:
                import csv as _csv
                for _r in reversed(list(_csv.DictReader(_csv_path.read_text(encoding="utf-8").splitlines()))):
                    if _r.get("event") == "OPENED" and _r.get("entry_price"):
                        _fb_entry = float(_r["entry_price"])
                        _fb_qty = max(1, int(float(_r.get("qty") or 1)))
                        if _r.get("side") in ("BUY", "SELL"):
                            _fb_side = _r["side"].upper()
                        break
            except Exception:
                pass
        if pnl is None and _fb_entry is not None:
            _px = float(last_c["close"])
            _en = float(_fb_entry)
            pnl = (_en - _px) * _fb_qty if _fb_side == "SELL" else (_px - _en) * _fb_qty
            if getattr(bridge, "active_entry", None) is None:
                bridge.active_entry = _en
                bridge.active_qty = _fb_qty
            _px = float(last_c["close"])
            _en = float(bridge.active_entry)
            _q = max(1, int(getattr(bridge, "active_qty", 1) or 1))
            _s = (getattr(bridge, "last_side", None) or getattr(bridge, "active_side", "SELL")).upper()
            pnl = (_en - _px) * _q if _s == "SELL" else (_px - _en) * _q
        print(f"Closed open position on exit: pnl={pnl}")
        logger.log_event(
            event="EXIT_CLOSE",
            symbol=last_c.get("symbol", "NSE-NIFTY"),
            side=(getattr(bridge, "last_side", None) or getattr(bridge, "active_side", None) or getattr(logger, "last_side", None) or "SELL"),
            qty=bridge.active_qty,
            entry_price=bridge.active_entry,
            exit_price=last_c["close"],
            pnl=pnl,
            candle_ts=last_c["timestamp"],
            snapshot=engine.account_snapshot,
        )
    logger.log_event(
        event="SESSION_SUMMARY",
        symbol="NSE-NIFTY",
                side=(getattr(bridge, "last_side", None) or getattr(bridge, "active_side", "SELL")),
        snapshot=engine.account_snapshot,
        note=f"lot={lot_size},sl={stop_offset},tp={target_offset},max_dt={max_trades_per_day},max_dl={max_daily_loss},win={entry_start}-{entry_end},live={int(live_mode)}",
    )
    print("Account snapshot:", engine.account_snapshot)
    print("Saved log to:", log_path)
