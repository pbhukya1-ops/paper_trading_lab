"""
Paper-mode tracker for Iron Butterfly, ATM +-2 Straddle, and Rolling Straddle.
Fetches live NIFTY spot price (with safe fallback) and captures per-leg entry LTP.
Logs to logs/options_algos_log.csv and sends a Telegram snapshot.
"""
import csv
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from strategies.options_algos import (
    build_iron_butterfly,
    build_atm_plus_minus_2_straddle,
    RollingStraddle,
)
from market_holidays import is_market_open_day
from options_helper import get_option_ltp, load_instruments_daily
from telegram_alerts import send_telegram_alert

IST = ZoneInfo("Asia/Kolkata")
OUT_LOG = "logs/options_algos_log.csv"


def _get_groww_client():
    """Initialize GrowwAPI safely if token is available."""
    token = os.getenv("GROWW_ACCESS_TOKEN", "").strip()
    if not token:
        return None
    try:
        from growwapi import GrowwAPI
        return GrowwAPI(token)
    except Exception:
        return None


def fetch_live_nifty_spot(groww, fallback: float = 25340.0) -> tuple[float, str]:
    """Try fetching live NIFTY spot price from Groww API, else return fallback."""
    if groww is None:
        return fallback, "fallback (no token)"
    try:
        res = groww.get_ltp(segment="CASH", exchange_trading_symbols=("NSE_NIFTY",))
        if isinstance(res, dict):
            val = res.get("NSE_NIFTY")
            if isinstance(val, dict):
                val = val.get("ltp") or val.get("last_price")
            if val and float(val) > 0:
                return float(val), "live"
    except Exception:
        pass
    return fallback, "fallback (API unavailable)"


def log_algo_snapshot(default_spot: float = 25340.0) -> None:
    open_day, reason = is_market_open_day()
    if not open_day:
        print(f"[ALGO TRACKER] Market closed: {reason}")
        return

    groww = _get_groww_client()
    spot_price, spot_src = fetch_live_nifty_spot(groww, fallback=default_spot)
    if spot_src != "live":
        print(f"[ALGO TRACKER] No live spot ({spot_src}); snapshot not logged.")
        send_telegram_alert(f"⚠️ Options snapshot skipped: no live spot ({spot_src})")
        return

    df = load_instruments_daily(groww)  # refreshes a missing or old cache
    now_str = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs("logs", exist_ok=True)

    rs = RollingStraddle(roll_pts=100.0)
    snapshots = [
        build_iron_butterfly(df, spot_price=spot_price, wing_width=200),
        build_atm_plus_minus_2_straddle(df, spot_price=spot_price),
        rs.evaluate(df, spot_price=spot_price),
    ]

    write_header = not os.path.exists(OUT_LOG)
    msg_lines = [
        f"🧭 Options Algos Snapshot ({now_str})",
        f"Spot: {spot_price:.2f} [{spot_src}]",
    ]

    with open(OUT_LOG, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(["timestamp", "strategy", "action", "symbol", "strike", "lot_size", "entry_ltp"])
        for snap in snapshots:
            if not snap:
                continue
            msg_lines.append(f"\n• {snap['strategy']}")
            for leg in snap["legs"]:
                o = leg["opt"]
                sym = o["trading_symbol"]
                entry_ltp = 0.0
                if groww is not None:
                    try:
                        ltp = get_option_ltp(groww, sym)
                        if ltp:
                            entry_ltp = round(float(ltp), 2)
                    except Exception:
                        entry_ltp = 0.0
                writer.writerow([
                    now_str,
                    snap["strategy"],
                    leg["action"],
                    sym,
                    o["strike_price"],
                    o["lot_size"],
                    entry_ltp,
                ])
                msg_lines.append(f"  {leg['action']} {sym} | LTP={entry_ltp}")

    full_msg = "\n".join(msg_lines)
    print(full_msg)
    send_telegram_alert(full_msg)


if __name__ == "__main__":
    log_algo_snapshot()
