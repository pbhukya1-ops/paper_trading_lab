from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def parse_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    s = raw.strip()
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


def load_quotes(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                obj["_dt"] = parse_ts(str(obj.get("ts_ist", "")))
                rows.append(obj)
        except json.JSONDecodeError:
            continue
    return rows


def load_trades(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        all_rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not all_rows:
        return []

    header = [c.strip() for c in all_rows[0]]
    has_header = any(h.lower() in {"ts", "timestamp", "event", "side", "pnl", "symbol"} for h in header)
    records: list[dict[str, str]] = []

    if has_header:
        for r in all_rows[1:]:
            rec = {header[i] if i < len(header) else f"col_{i}": r[i].strip() for i in range(len(r))}
            records.append(rec)
    else:
        for r in all_rows:
            rec = {
                "ts": r[0].strip() if len(r) > 0 else "",
                "source": r[1].strip() if len(r) > 1 else "",
                "event": r[2].strip() if len(r) > 2 else "",
                "symbol": r[3].strip() if len(r) > 3 else "",
                "side": r[4].strip() if len(r) > 4 else "",
                "raw": ",".join(c.strip() for c in r),
            }
            records.append(rec)
    return records


def summarize_symbol(quotes: list[dict[str, Any]], sym: str) -> dict[str, Any]:
    prices: list[float] = []
    errors = 0
    for q_row in quotes:
        payload = q_row.get(sym)
        if not isinstance(payload, dict):
            continue
        if "error" in payload:
            errors += 1
            continue
        lp = payload.get("last_price")
        if isinstance(lp, (int, float)):
            prices.append(float(lp))
    if not prices:
        return {"count": 0, "errors": errors, "min": None, "max": None, "last": None}
    return {
        "count": len(prices),
        "errors": errors,
        "min": min(prices),
        "max": max(prices),
        "last": prices[-1],
    }


def extract_trade_ts(rec: dict[str, str]) -> datetime | None:
    for key in ("ts", "timestamp", "ts_ist", "time_ist", "datetime", "date", "time", "logged_at", "col_0"):
        dt = parse_ts(rec.get(key))
        if dt is not None:
            return dt
    return None


def nearest_quote_ltp(
    quotes: list[dict[str, Any]],
    target_dt: datetime | None,
    sym: str,
    max_gap_sec: float = 300.0,
) -> tuple[float | None, float | None, bool]:
    """Return (last_price_or_None, gap_seconds_or_None, is_stale)."""
    if target_dt is None:
        return None, None, True
    best_diff: float | None = None
    best_lp: float | None = None
    for q_row in quotes:
        q_dt = q_row.get("_dt")
        payload = q_row.get(sym)
        if not isinstance(q_dt, datetime) or not isinstance(payload, dict):
            continue
        lp = payload.get("last_price")
        if not isinstance(lp, (int, float)):
            continue
        diff = abs((q_dt - target_dt).total_seconds())
        if best_diff is None or diff < best_diff:
            best_diff = diff
            best_lp = float(lp)
    if best_diff is None:
        return None, None, True
    if best_diff > max_gap_sec:
        return None, round(best_diff, 1), True
    return best_lp, round(best_diff, 1), False


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Groww quotes JSONL against trades_log.csv")
    parser.add_argument("--quotes", default="logs/groww_quotes.log")
    parser.add_argument("--trades", default="logs/trades_log.csv")
    parser.add_argument("--limit", type=int, default=10, help="Recent trade events to align")
    parser.add_argument("--max-gap-sec", type=float, default=300.0, help="Max allowed gap in seconds (default: 300)")
    args = parser.parse_args()

    quotes = load_quotes(Path(args.quotes))
    trades = load_trades(Path(args.trades))

    print(f"QUOTES_COUNT: {len(quotes)}")
    for sym in ("NIFTY", "RELIANCE"):
        print(f"QUOTE_SUMMARY {sym}: {summarize_symbol(quotes, sym)}")

    event_counts: dict[str, int] = {}
    for rec in trades:
        ev = rec.get("event") or rec.get("col_2") or "UNKNOWN"
        event_counts[ev] = event_counts.get(ev, 0) + 1
    print(f"TRADES_COUNT: {len(trades)} | EVENTS: {event_counts}")

    print(f"\n--- RECENT TRADES vs NEAREST GROWW QUOTE (max_gap={args.max_gap_sec}s) ---")
    for rec in trades[-max(1, args.limit) :]:
        dt = extract_trade_ts(rec)
        ev = rec.get("event") or rec.get("col_2") or "?"
        sym_raw = (rec.get("symbol") or rec.get("col_3") or "").upper()
        side = rec.get("side") or rec.get("col_4") or "?"
        lookup_sym = "RELIANCE" if "RELIANCE" in sym_raw else "NIFTY"
        near_ltp, gap_sec, is_stale = nearest_quote_ltp(quotes, dt, lookup_sym, args.max_gap_sec)
        ts_label = dt.isoformat(timespec="seconds") if dt else (rec.get("ts") or rec.get("col_0") or "?")

        trade_price = None
        for pk in ("price", "fill_price", "entry_price", "exit_price", "avg_price", "col_5"):
            raw_p = rec.get(pk, "").strip()
            if raw_p:
                try:
                    trade_price = float(raw_p)
                    break
                except ValueError:
                    pass

        pnl_val = rec.get("pnl") or rec.get("day_pnl") or rec.get("col_6") or ""
        slippage = None
        if not is_stale and trade_price is not None and near_ltp is not None:
            slippage = round(near_ltp - trade_price, 2)
        slip_str = f"{slippage}" if not is_stale else f"None (STALE gap={gap_sec}s)"

        print(
            f"{ts_label} | {ev} | {sym_raw or '?'} | {side} "
            f"| trade_px={trade_price} | nearest_{lookup_sym}_ltp={near_ltp} "
            f"| slip={slip_str} | pnl={pnl_val or '?'}"
        )


if __name__ == "__main__":
    main()
