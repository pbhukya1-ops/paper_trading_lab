"""
Calculates Gross PnL, Slippage, Brokerage/Charges, and Net PnL
for strategies logged in logs/options_algos_log.csv.
"""
import csv
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from options_helper import get_option_ltp
from risk_guard import RiskGuard
from telegram_alerts import send_telegram_alert

IST = ZoneInfo("Asia/Kolkata")
OUT_LOG = "logs/options_algos_log.csv"


def _get_groww_client():
    token = os.getenv("GROWW_ACCESS_TOKEN", "").strip()
    if not token:
        return None
    try:
        from growwapi import GrowwAPI
        return GrowwAPI(token)
    except Exception:
        return None


def compute_pnl_report(target_date: str | None = None, slippage_pct: float = 0.005) -> str:
    today = target_date or datetime.now(IST).strftime("%Y-%m-%d")
    if not os.path.exists(OUT_LOG):
        return f"📊 Algos PnL ({today})\nNo {OUT_LOG} found."

    groww = _get_groww_client()
    rg = RiskGuard()
    strategy_stats: dict[str, dict] = {}
    skipped = 0
    seen: set = set()  # a restart logs the same legs again; count the first only

    with open(OUT_LOG, "r", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ts = row.get("timestamp", "")
            if today not in ts:
                continue
            strat = row.get("strategy", "UNKNOWN")
            action = row.get("action", "BUY").upper()
            sym = row.get("symbol", "")
            key = (strat, action, sym)
            if key in seen:
                continue
            try:
                lot = int(float(row.get("lot_size", 65)))
                entry_ltp = float(row.get("entry_ltp", 0.0) or 0.0)
            except ValueError:
                continue

            exit_ltp = 0.0
            if groww is not None and sym:
                try:
                    live = get_option_ltp(groww, sym)
                    if live and float(live) > 0:
                        exit_ltp = float(live)
                except Exception:
                    pass

            if entry_ltp <= 0 or exit_ltp <= 0:
                skipped += 1
                continue
            seen.add(key)
            buy_val = entry_ltp * lot if action == "BUY" else exit_ltp * lot
            sell_val = exit_ltp * lot if action == "BUY" else entry_ltp * lot
            gross = (exit_ltp - entry_ltp) * lot if action == "BUY" else (entry_ltp - exit_ltp) * lot
            slippage = (buy_val + sell_val) * slippage_pct
            charges = rg.estimate_charges(buy_val, sell_val, orders=2)
            net = gross - slippage - charges

            st = strategy_stats.setdefault(strat, {"legs": 0, "gross": 0.0, "charges": 0.0, "slippage": 0.0, "net": 0.0})
            st["legs"] += 1
            st["gross"] += gross
            st["charges"] += charges
            st["slippage"] += slippage
            st["net"] += net

    if not strategy_stats:
        return f"📊 Algos PnL ({today})\nNo priced legs for today (skipped {skipped}: LTP missing)."

    lines = [f"📊 Options Algos Net PnL ({today})"]
    for strat, st in strategy_stats.items():
        lines.append(
            f"\n• {strat} ({st['legs']} legs)\n"
            f"  Gross: ₹{st['gross']:.2f} | Slippage: ₹{st['slippage']:.2f} | Charges: ₹{st['charges']:.2f}\n"
            f"  Net PnL: ₹{st['net']:.2f}"
        )
    if skipped:
        lines.append(f"\n⚠️ {skipped} legs skipped (LTP missing), totals are incomplete.")
    return "\n".join(lines)


if __name__ == "__main__":
    report = compute_pnl_report()
    print(report)
    send_telegram_alert(report)
