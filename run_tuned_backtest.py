import csv
import os
import sys
from datetime import datetime

sys.path.insert(0, "/data/data/com.termux/files/home/paper_trading_lab")

from growwapi import GrowwAPI
from growwapi.groww.exceptions import GrowwAPIAuthenticationException
from app.paper_engine import PaperEngine
from brokers.groww_feed import fetch_groww_historical_candles
from brokers.token_manager import resolve_groww_token
from brokers.trade_logger import TradeLogger
from brokers.tuned_bridge import TunedPaperBridge
from strategies import get_strategy

ENV_PATH = "/data/data/com.termux/files/home/paper_trading_lab/.env"
DEFAULT_CSV_PATH = "/data/data/com.termux/files/home/paper_trading_lab/data/nifty_5m_sample.csv"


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


def parse_ts(val) -> datetime:
    if isinstance(val, datetime):
        return val
    s = str(val).strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S%z",
    ):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return datetime.fromisoformat(s)


def load_candles_from_csv(csv_path: str, interval_label: str = "5m") -> list:
    candles_out = []
    with open(csv_path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            candles_out.append(
                {
                    "timestamp": parse_ts(r["timestamp"]),
                    "open": float(r["open"]),
                    "high": float(r["high"]),
                    "low": float(r["low"]),
                    "close": float(r["close"]),
                    "volume": int(float(r.get("volume", 0) or 0)),
                    "interval": interval_label,
                }
            )
    return candles_out


def main() -> None:
    env = load_env(ENV_PATH)
    lot_size = int(os.getenv("LOT_SIZE", "1"))
    stop_offset = float(os.getenv("STOP_OFFSET", "25.0"))
    target_offset = float(os.getenv("TARGET_OFFSET", "50.0"))
    days = int(os.getenv("DAYS", "5"))
    max_trades_per_day = int(os.getenv("MAX_TRADES_PER_DAY", "4"))
    max_daily_loss = float(os.getenv("MAX_DAILY_LOSS", "50.0"))
    entry_start = os.getenv("ENTRY_START", "09:15")
    entry_end = os.getenv("ENTRY_END", "14:30")
    log_path = os.getenv(
        "TRADE_LOG_PATH",
        "/data/data/com.termux/files/home/paper_trading_lab/logs/trades_log.csv",
    )
    csv_override = os.getenv("CANDLES_CSV", "").strip()

    logger = TradeLogger(csv_path=log_path, mode="backtest")

    if csv_override and os.path.exists(csv_override):
        candles = load_candles_from_csv(csv_override, interval_label="5m")
    else:
        token = resolve_groww_token(env=env, env_path=ENV_PATH, force_refresh=False)
        api = GrowwAPI(token)
        try:
            candles = fetch_groww_historical_candles(
                api=api,
                groww_symbol="NSE-NIFTY",
                days=days,
                interval_label="5m",
            )
        except GrowwAPIAuthenticationException:
            print("[AUTH] Token expired/invalid. Refreshing via TOTP & updating .env...")
            env = load_env(ENV_PATH)
            token = resolve_groww_token(env=env, env_path=ENV_PATH, force_refresh=True)
            api = GrowwAPI(token)
            try:
                candles = fetch_groww_historical_candles(
                    api=api,
                    groww_symbol="NSE-NIFTY",
                    days=days,
                    interval_label="5m",
                )
            except Exception as exc:
                if os.path.exists(DEFAULT_CSV_PATH):
                    print(f"[WARN] Historical API failed ({exc}). Falling back to {DEFAULT_CSV_PATH}")
                    candles = load_candles_from_csv(DEFAULT_CSV_PATH, interval_label="5m")
                else:
                    raise
        except Exception as exc:
            if os.path.exists(DEFAULT_CSV_PATH):
                print(f"[WARN] Historical API failed ({exc}). Falling back to {DEFAULT_CSV_PATH}")
                candles = load_candles_from_csv(DEFAULT_CSV_PATH, interval_label="5m")
            else:
                raise

    for c in candles:
        if isinstance(c, dict) and "timestamp" in c:
            c["timestamp"] = parse_ts(c["timestamp"])

    print(
        f"Fetched {len(candles)} candles | lot_size={lot_size} sl_off={stop_offset} "
        f"tp_off={target_offset} max_day_trades={max_trades_per_day} "
        f"max_day_loss={max_daily_loss} window={entry_start}-{entry_end}"
    )

    active_strategy = get_strategy()
    print(f"Active strategy: {active_strategy.name} (style={active_strategy.style})")
    engine = PaperEngine()
    bridge = TunedPaperBridge(
        engine=engine,
        lot_size=lot_size,
        capital_fraction=0.5,
        stop_offset=stop_offset,
        target_offset=target_offset,
        max_trades_per_day=max_trades_per_day,
        max_daily_loss=max_daily_loss,
        entry_start=entry_start,
        entry_end=entry_end,
        logger=logger,
    )

    use_strategy_engine = os.getenv("STRATEGY_DRIVEN", "1") == "1"
    if not use_strategy_engine:
        for _idx, c in enumerate(candles):
            if _idx >= 5:
                _sig = active_strategy.evaluate(candles[: _idx + 1])
            bridge.handle_candle(c)
    else:
        pos = None  # {"side", "entry", "sl", "tp"}
        day_trades = {}
        day_pnl = {}
        realized_total = 0.0
        completed = 0
        for _idx, c in enumerate(candles):
            ts_str = str(c.get("timestamp", ""))
            tdate = ts_str[:10]
            hhmm = ts_str[11:16] if len(ts_str) >= 16 else ""
            px = float(c["close"])
            hi = float(c.get("high", px))
            lo = float(c.get("low", px))

            day_trades.setdefault(tdate, 0)
            day_pnl.setdefault(tdate, 0.0)

            # Active position exit check (SL / TP)
            if pos is not None:
                exit_px, reason = None, None
                if pos["side"] == "BUY":
                    if lo <= pos["sl"]:
                        exit_px, reason = min(pos["sl"], float(c.get("open", pos["sl"]))), "SL_HIT"
                    elif hi >= pos["tp"]:
                        exit_px, reason = pos["tp"], "TP_HIT"
                else:
                    if hi >= pos["sl"]:
                        exit_px, reason = max(pos["sl"], float(c.get("open", pos["sl"]))), "SL_HIT"
                    elif lo <= pos["tp"]:
                        exit_px, reason = pos["tp"], "TP_HIT"

                if exit_px is None and hhmm >= "15:10":
                    exit_px, reason = px, "EXIT_CLOSE"

                if exit_px is not None:
                    pnl = (exit_px - pos["entry"]) if pos["side"] == "BUY" else (pos["entry"] - exit_px)
                    pnl = round(pnl * lot_size, 2)
                    day_pnl[tdate] += pnl
                    realized_total = round(realized_total + pnl, 2)
                    completed += 1
                    print(f"[{ts_str}] {reason} ({pos['side']}) exit={exit_px:.2f} pnl={pnl}")
                    logger.log_event(
                        event=reason, symbol="NSE-NIFTY", side=pos["side"], qty=lot_size,
                        entry_price=pos["entry"], exit_price=exit_px, sl=pos["sl"], tp=pos["tp"],
                        pnl=pnl, candle_ts=ts_str, snapshot=engine.account_snapshot
                    )
                    pos = None
                    continue

            # Strategy-driven entry check within window & risk limits
            if (
                pos is None
                and _idx >= 5
                and entry_start <= hhmm <= entry_end
                and day_trades[tdate] < max_trades_per_day
                and day_pnl[tdate] > -max_daily_loss
            ):
                sig = active_strategy.evaluate(candles[: _idx + 1])
                if sig.action in ("BUY", "SELL"):
                    sl_pts = float(stop_offset or sig.sl_points)
                    tp_pts = float(target_offset or sig.tp_points)
                    sl_px = (px - sl_pts) if sig.action == "BUY" else (px + sl_pts)
                    tp_px = (px + tp_pts) if sig.action == "BUY" else (px - tp_pts)
                    pos = {"side": sig.action, "entry": px, "sl": sl_px, "tp": tp_px}
                    day_trades[tdate] += 1
                    print(f"[{ts_str}] OPENED {sig.action} ({active_strategy.name}:{sig.reason}) entry={px:.2f} sl={sl_px:.2f} tp={tp_px:.2f}")
                    logger.log_event(
                        event="OPENED", symbol="NSE-NIFTY", side=sig.action, qty=lot_size,
                        entry_price=px, sl=sl_px, tp=tp_px, candle_ts=ts_str,
                        snapshot=engine.account_snapshot
                    )

    if hasattr(bridge, "finalize"):
        bridge.finalize()


    # Append SESSION_SUMMARY row for summarize_logs.py
    import csv as _csv
    from datetime import datetime as _dt
    _log_p = os.getenv("TRADE_LOG_PATH", "/data/data/com.termux/files/home/paper_trading_lab/logs/trades_log.csv")
    _snap = engine.snapshot() if hasattr(engine, "snapshot") else {}
    _cap = _snap.get("capital", _snap.get("starting_capital", 100000.0))
    _rpnl = _snap.get("realized_pnl", 0.0)
    _close_events = {"SL_HIT", "TP_HIT", "FORCE_CLOSED", "EXIT_CLOSE"}
    _closed_from_log = 0
    _pnl_from_log = 0.0
    if os.path.exists(_log_p) and os.path.getsize(_log_p) > 0:
        with open(_log_p, "r", encoding="utf-8") as _cf:
            for _r in _csv.DictReader(_cf):
                _ev = _r.get("event", "")
                if _ev in _close_events:
                    _closed_from_log += 1
                if _ev != "SESSION_SUMMARY" and _r.get("pnl", "") != "":
                    try:
                        _pnl_from_log += float(_r["pnl"])
                    except ValueError:
                        pass
    _ct = _snap.get("completed_trade_count")
    if not _ct:
        _ct = _closed_from_log
    if _rpnl == 0.0 and _pnl_from_log != 0.0:
        _rpnl = round(_pnl_from_log, 2)
    _fields = ["event", "logged_at", "mode", "capital", "realized_pnl", "completed_trades", "note"]
    _file_exists = os.path.exists(_log_p) and os.path.getsize(_log_p) > 0
    _existing_hdr = []
    if _file_exists:
        with open(_log_p, "r", encoding="utf-8") as _rf:
            _existing_hdr = next(_csv.reader(_rf), [])
    _use_hdr = _existing_hdr if _existing_hdr else _fields
    _row = {
        "event": "SESSION_SUMMARY",
        "logged_at": _dt.now().strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "backtest",
        "capital": _cap,
        "realized_pnl": _rpnl,
        "completed_trades": _ct,
        "note": f"sl={stop_offset},tp={target_offset},max_tr={max_trades_per_day},max_loss={max_daily_loss}",
    }
    with open(_log_p, "a", newline="", encoding="utf-8") as _wf:
        _w = _csv.DictWriter(_wf, fieldnames=_use_hdr, extrasaction="ignore")
        if not _file_exists:
            _w.writeheader()
        _w.writerow({k: _row.get(k, "") for k in _use_hdr})

if __name__ == "__main__":
    main()
