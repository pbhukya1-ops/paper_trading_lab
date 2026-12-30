import csv
from collections import defaultdict
from pathlib import Path

def calc_slippage(ltp: float, pct: float = 0.005, min_pts: float = 0.50) -> float:
    return max(min_pts, round(float(ltp) * pct, 2))

def summarize_trades(csv_path: str = "logs/trades_log.csv") -> str:
    path = Path(csv_path)
    if not path.exists():
        return "No trades_log.csv found."

    by_strat = defaultdict(list)
    with path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            pnl_raw = row.get("pnl") or row.get("realized_pnl") or ""
            strat = (row.get("strategy") or row.get("tag") or "unknown").strip()
            try:
                if pnl_raw != "":
                    by_strat[strat].append(float(pnl_raw))
            except ValueError:
                continue

    if not by_strat:
        return "No closed trade PnL rows yet."

    lines = ["📊 Per-Strategy EOD Metrics"]
    for strat, pnls in by_strat.items():
        n = len(pnls)
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        win_rate = (len(wins) / n) * 100.0 if n else 0.0
        gross_win = sum(wins)
        gross_loss = abs(sum(losses))
        pf = (gross_win / gross_loss) if gross_loss > 0 else float("inf")
        expectancy = sum(pnls) / n if n else 0.0

        # Max Drawdown
        eq = 0.0
        peak = 0.0
        max_dd = 0.0
        for p in pnls:
            eq += p
            peak = max(peak, eq)
            max_dd = max(max_dd, peak - eq)

        pf_str = f"{pf:.2f}" if pf != float("inf") else "∞"
        lines.append(
            f"• {strat} ({n} trades)\n"
            f"  Win: {win_rate:.1f}% | PF: {pf_str} | MaxDD: ₹{max_dd:.2f} | Exp: ₹{expectancy:.2f}"
        )
    return "\n".join(lines)

if __name__ == "__main__":
    print(summarize_trades())
