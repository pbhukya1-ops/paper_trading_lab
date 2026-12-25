"""
Lightweight paper-mode tracker for Iron Butterfly, VT_917, and Rolling Straddle.
Logs generated legs to logs/options_algos_log.csv and sends a Telegram summary.
"""
import csv
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd

from strategies.options_algos import (
    build_iron_butterfly,
    build_atm_plus_minus_2_straddle,
    RollingStraddle,
)
from telegram_alerts import send_telegram_alert

IST = ZoneInfo("Asia/Kolkata")
CACHE_PATH = "logs/instruments_cache.csv"
OUT_LOG = "logs/options_algos_log.csv"


def log_algo_snapshot(spot_price: float = 25340.0) -> None:
    if not os.path.exists(CACHE_PATH):
        print(f"[ALGO TRACKER] Missing {CACHE_PATH}")
        return

    df = pd.read_csv(CACHE_PATH, low_memory=False)
    now_str = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs("logs", exist_ok=True)

    rs = RollingStraddle(roll_pts=100.0)
    snapshots = [
        build_iron_butterfly(df, spot_price=spot_price, wing_width=200),
        build_atm_plus_minus_2_straddle(df, spot_price=spot_price),
        rs.evaluate(df, spot_price=spot_price),
    ]

    write_header = not os.path.exists(OUT_LOG)
    msg_lines = [f"🧭 Options Algos Snapshot ({now_str})", f"Spot: {spot_price}"]

    with open(OUT_LOG, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(["timestamp", "strategy", "action", "symbol", "strike", "lot_size"])
        for snap in snapshots:
            if not snap:
                continue
            msg_lines.append(f"\n• {snap['strategy']}")
            for leg in snap["legs"]:
                o = leg["opt"]
                writer.writerow([
                    now_str,
                    snap["strategy"],
                    leg["action"],
                    o["trading_symbol"],
                    o["strike_price"],
                    o["lot_size"],
                ])
                msg_lines.append(f"  {leg['action']} {o['trading_symbol']}")

    full_msg = "\n".join(msg_lines)
    print(full_msg)
    send_telegram_alert(full_msg)


if __name__ == "__main__":
    log_algo_snapshot(spot_price=25340.0)
