from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, time as dt_time
from pathlib import Path
from zoneinfo import ZoneInfo

from brokers.groww_broker import GrowwReadOnlyBroker

IST = ZoneInfo("Asia/Kolkata")
START_TIME = dt_time(9, 15)
END_TIME = dt_time(14, 30)


def latest_trade_marker(trades_csv: Path) -> str:
    if not trades_csv.exists():
        return ""
    lines = [ln.strip() for ln in trades_csv.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def in_market_window(now_ist: datetime) -> bool:
    if now_ist.weekday() >= 5:
        return False
    t = now_ist.time()
    return START_TIME <= t <= END_TIME


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only Groww quote logger")
    parser.add_argument("--interval", type=int, default=60, help="Seconds between polls")
    parser.add_argument("--once", action="store_true", help="Run a single poll outside window check")
    parser.add_argument("--log-file", default="logs/groww_quotes.log")
    parser.add_argument("--trades-csv", default="logs/trades_log.csv")
    args = parser.parse_args()

    log_path = Path(args.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    trades_path = Path(args.trades_csv)

    broker = GrowwReadOnlyBroker.from_env()

    while True:
        now_ist = datetime.now(IST)
        if args.once or in_market_window(now_ist):
            row: dict[str, object] = {
                "ts_ist": now_ist.isoformat(timespec="seconds"),
                "latest_trade": latest_trade_marker(trades_path),
            }
            for sym in ("NIFTY", "RELIANCE"):
                try:
                    q = broker.get_quote(sym)
                    row[sym] = {
                        "last_price": q.get("last_price"),
                        "day_change": q.get("day_change"),
                        "volume": q.get("volume"),
                    }
                except Exception as exc:
                    row[sym] = {"error": f"{type(exc).__name__}: {exc}"}

            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

            if args.once:
                print("WROTE:", row)
                break
        else:
            if now_ist.time() > END_TIME:
                break

        time.sleep(max(5, args.interval))


if __name__ == "__main__":
    main()
