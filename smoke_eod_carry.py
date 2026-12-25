import csv
import inspect
import os
import pathlib
import sys

import eod_carry


def find_decide_fn():
    for name in ("evaluate_eod_carry", "decide_eod_carry", "decide_carry", "plan_eod_carry"):
        fn = getattr(eod_carry, name, None)
        if callable(fn):
            return name, fn
    for name, obj in inspect.getmembers(eod_carry, inspect.isfunction):
        if "carry" in name:
            return name, obj
    raise RuntimeError("No carry decision function found in eod_carry.py")


def call_with_pnl(fn, day_pnl: float, open_lots: int = 1, unrealized_pnl: float = 0.0, trade_date: str = "2026-12-22"):
    sig = inspect.signature(fn)
    kwargs = {}
    for name, param in sig.parameters.items():
        if name in ("day_pnl", "realized_pnl", "pnl"):
            kwargs[name] = day_pnl
        elif name in ("open_lots", "positions", "qty", "lots"):
            kwargs[name] = open_lots
        elif name in ("unrealized_pnl", "floating_pnl"):
            kwargs[name] = unrealized_pnl
        elif name in ("trade_date", "session_date", "date"):
            kwargs[name] = trade_date
        elif param.default is inspect.Parameter.empty:
            kwargs[name] = None
    return fn(**kwargs)


def latest_csv_exit_pnl(csv_path: pathlib.Path):
    if not csv_path.exists():
        return None
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in reversed(rows):
        if row.get("event") == "EXIT_CLOSE" and row.get("pnl") not in (None, ""):
            return float(row["pnl"])
    return None


def main():
    fn_name, fn = find_decide_fn()

    os.environ["CARRY_REQUIRE_POSITIVE_DAY"] = "1"
    neg_res = call_with_pnl(fn, -83.8, open_lots=1, unrealized_pnl=0.0, trade_date="2026-12-22")
    zero_res = call_with_pnl(fn, 0.0, open_lots=1, unrealized_pnl=0.0, trade_date="2026-12-22")
    pos_res = call_with_pnl(fn, 125.0, open_lots=1, unrealized_pnl=500.0, trade_date="2026-12-22")

    neg_text = str(neg_res)
    zero_text = str(zero_res)
    pos_text = str(pos_res)

    assert "False" in neg_text or "not_positive" in neg_text or "HOLD" in neg_text, f"Unexpected neg_res: {neg_res}"
    assert "False" in zero_text or "not_positive" in zero_text or "HOLD" in zero_text, f"Unexpected zero_res: {zero_res}"
    assert "True" in pos_text or "conditional_carry_approved" in pos_text, f"Unexpected pos_res: {pos_res}"

    csv_pnl = latest_csv_exit_pnl(pathlib.Path("logs/trades_log.csv"))
    print(f"SMOKE_OK fn={fn_name} neg={neg_res} zero={zero_res} pos={pos_res} latest_exit_pnl={csv_pnl}")


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
