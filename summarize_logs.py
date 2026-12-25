import csv
import os
from collections import defaultdict

log_path = os.getenv("TRADE_LOG_PATH", "/data/data/com.termux/files/home/paper_trading_lab/logs/trades_log.csv")
if not os.path.exists(log_path):
    print("Log file not found:", log_path)
    raise SystemExit(0)

by_day = defaultdict(lambda: {"trades": 0, "sl": 0, "tp": 0, "other_close": 0, "pnl": 0.0})
summaries = []

with open(log_path, "r", encoding="utf-8") as f:
    reader = csv.DictReader(f)
    for row in reader:
        ev = row.get("event", "")
        ts = row.get("candle_ts") or row.get("logged_at") or ""
        day = ts[:10] if len(ts) >= 10 else "unknown"
        pnl_raw = row.get("pnl", "")

        if ev == "OPENED":
            by_day[day]["trades"] += 1
        elif ev in ("SL_HIT", "TP_HIT", "FORCE_CLOSED", "EXIT_CLOSE"):
            if ev == "SL_HIT":
                by_day[day]["sl"] += 1
            elif ev == "TP_HIT":
                by_day[day]["tp"] += 1
            else:
                by_day[day]["other_close"] += 1
            if pnl_raw != "":
                try:
                    by_day[day]["pnl"] += float(pnl_raw)
                except ValueError:
                    pass
        elif ev == "SESSION_SUMMARY":
            summaries.append(row)

print("=== DAY-WISE TRADE & P&L SUMMARY ===")
for day in sorted(by_day.keys()):
    d = by_day[day]
    print(
        f"{day} | opened={d['trades']} sl={d['sl']} tp={d['tp']} "
        f"other_close={d['other_close']} net_pnl={d['pnl']:.2f}"
    )

print("\n=== RECENT SESSION SUMMARIES ===")
for s in summaries[-5:]:
    print(
        f"logged_at={s.get('logged_at')} mode={s.get('mode')} "
        f"capital={s.get('capital')} realized_pnl={s.get('realized_pnl')} "
        f"completed={s.get('completed_trades')} note={s.get('note')}"
    )
