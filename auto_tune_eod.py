#!/usr/bin/env python3
"""Layer 2: Post-Market (EOD) Auto-Tuner & Performance Analyzer."""
import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TRADES_CSV = BASE_DIR / "logs" / "trades_log.csv"
WS_LOG = BASE_DIR / "logs" / "groww_ws_quotes.log"
REPORT_JSON = BASE_DIR / "logs" / "eod_tune_report.json"


def analyze_trades():
    if not TRADES_CSV.exists():
        return {"total_trades": 0, "note": "trades_log.csv not found"}

    total = 0
    wins = 0
    losses = 0
    gross_win = 0.0
    gross_loss = 0.0
    by_reason = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})

    with TRADES_CSV.open("r", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            pnl_raw = row.get("pnl") or row.get("net_pnl") or row.get("points") or ""
            try:
                pnl = float(pnl_raw)
            except ValueError:
                continue

            total += 1
            if pnl > 0:
                wins += 1
                gross_win += pnl
            elif pnl < 0:
                losses += 1
                gross_loss += abs(pnl)

            reason = (row.get("reason") or row.get("strategy") or "unknown").strip()
            bucket = "other"
            for key in ("orb", "trend", "mr", "choppy", "ema_5_13", "ema_9_21"):
                if key in reason.lower():
                    bucket = key
                    break
            by_reason[bucket]["trades"] += 1
            if pnl > 0:
                by_reason[bucket]["wins"] += 1
            by_reason[bucket]["pnl"] = round(by_reason[bucket]["pnl"] + pnl, 2)

    net_pnl = round(gross_win - gross_loss, 2)
    win_rate = round((wins / total) * 100.0, 1) if total else 0.0
    pf = round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)

    return {
        "total_trades": total,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": win_rate,
        "net_pnl": net_pnl,
        "profit_factor": pf,
        "by_regime": dict(by_reason),
    }


def analyze_ws_volatility():
    if not WS_LOG.exists():
        return {"ticks": 0, "suggested_avg_rng_cutoff": 18.0, "note": "groww_ws_quotes.log not found"}

    nifty_prices = []
    with WS_LOG.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if "NIFTY" not in line.upper():
                continue
            parts = line.replace(",", " ").split()
            for p in parts:
                try:
                    val = float(p)
                    if 15000.0 <= val <= 40000.0:
                        nifty_prices.append(val)
                        break
                except ValueError:
                    continue

    if len(nifty_prices) < 20:
        return {
            "ticks": len(nifty_prices),
            "suggested_avg_rng_cutoff": 18.0,
            "note": "Not enough NIFTY ticks yet to compute volatility",
        }

    # Estimate 5m-like bucket ranges using chunks of 10 ticks
    bucket_ranges = []
    step = max(5, len(nifty_prices) // 30)
    for i in range(0, len(nifty_prices) - step + 1, step):
        chunk = nifty_prices[i : i + step]
        bucket_ranges.append(max(chunk) - min(chunk))

    avg_rng = sum(bucket_ranges) / len(bucket_ranges) if bucket_ranges else 15.0
    suggested_cutoff = round(max(12.0, min(28.0, avg_rng * 1.15)), 1)
    suggested_sl = round(max(12.0, min(35.0, avg_rng * 1.0)), 1)
    suggested_tp = round(max(20.0, min(60.0, avg_rng * 1.7)), 1)

    return {
        "ticks": len(nifty_prices),
        "observed_avg_bucket_range": round(avg_rng, 2),
        "suggested_avg_rng_cutoff": suggested_cutoff,
        "suggested_sl": suggested_sl,
        "suggested_tp": suggested_tp,
    }


def main():
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "trades_summary": analyze_trades(),
        "volatility_summary": analyze_ws_volatility(),
    }

    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=== EOD AUTO-TUNE REPORT ===")
    ts = report["trades_summary"]
    vs = report["volatility_summary"]
    print(f"Trades      : {ts.get('total_trades', 0)} (W: {ts.get('wins', 0)} / L: {ts.get('losses', 0)} | WR: {ts.get('win_rate_pct', 0)}%)")
    print(f"Net PnL     : {ts.get('net_pnl', 0.0)} | Profit Factor: {ts.get('profit_factor', 0.0)}")
    if ts.get("by_regime"):
        print("By Regime   :")
        for k, v in ts["by_regime"].items():
            print(f"  - {k:10s}: trades={v['trades']} wins={v['wins']} pnl={v['pnl']}")
    print(f"WS Ticks    : {vs.get('ticks', 0)}")
    print(f"Next-Day Cut: avg_rng_cutoff={vs.get('suggested_avg_rng_cutoff', 18.0)} | SL={vs.get('suggested_sl', 25.0)} | TP={vs.get('suggested_tp', 45.0)}")
    print(f"Saved report: {REPORT_JSON}")


if __name__ == "__main__":
    main()
