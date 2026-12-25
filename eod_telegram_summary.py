import csv
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from telegram_alerts import send_telegram_alert

IST = ZoneInfo("Asia/Kolkata")
LOG_FILE = "logs/options_signals_log.csv"


def build_eod_summary(target_date: str | None = None) -> str:
    today = target_date or datetime.now(IST).strftime("%Y-%m-%d")
    if not os.path.exists(LOG_FILE):
        return f"📊 paper_trading_lab EOD ({today})\nNo options_signals_log.csv found yet."

    total = 0
    buys = 0
    sells = 0
    strategies = {}

    with open(LOG_FILE, "r", encoding="utf-8", errors="ignore") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                continue
            line = " ".join(row)
            if today not in line:
                continue
            total += 1
            if "BUY" in line:
                buys += 1
            elif "SELL" in line:
                sells += 1

    lines = [
        f"📊 paper_trading_lab EOD Summary",
        f"Date: {today}",
        f"Total Option Signals: {total}",
        f"BUY: {buys} | SELL: {sells}",
        f"Mode: PAPER (Live orders blocked)",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    msg = build_eod_summary()
    print(msg)
    sent = send_telegram_alert(msg)
    print(f"\nTelegram EOD sent: {sent}")
