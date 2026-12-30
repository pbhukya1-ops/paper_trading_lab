import json
from pathlib import Path
from datetime import datetime
import pandas as pd
import yfinance as yf

SYMBOL = "^NSEI"
OUT_JSON = Path("logs/mtf_sr_levels.json")

# Timeframe config: (yfinance interval, period, resample_rule_or_None, pivot_window, top_n)
TIMEFRAMES = {
    "1M":  ("1mo", "10y", None,  2, 3),
    "1D":  ("1d",  "2y",  None,  3, 4),
    "4H":  ("1h",  "60d", "4h",  3, 4),
    "1H":  ("1h",  "60d", None,  3, 4),
    "30m": ("30m", "30d", None,  3, 4),
    "15m": ("15m", "15d", None,  3, 4),
}

def cluster_levels(prices, tol_pct=0.0015):
    """Group nearby price levels into averaged S/R zones."""
    if not prices:
        return []
    prices = sorted(prices)
    clusters = [[prices[0]]]
    for p in prices[1:]:
        if abs(p - clusters[-1][-1]) / clusters[-1][-1] <= tol_pct:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    # Sort by number of touches (strength), then average price
    scored = [(round(sum(c) / len(c), 2), len(c)) for c in clusters]
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored

def find_sr(df: pd.DataFrame, window: int = 3, top_n: int = 4):
    if df is None or df.empty or len(df) < (window * 2 + 1):
        return [], [], None

    highs = df["High"].values.flatten()
    lows = df["Low"].values.flatten()
    last_close = float(df["Close"].values.flatten()[-1])

    piv_highs, piv_lows = [], []
    for i in range(window, len(df) - window):
        h_slice = highs[i - window : i + window + 1]
        l_slice = lows[i - window : i + window + 1]
        if highs[i] == max(h_slice):
            piv_highs.append(float(highs[i]))
        if lows[i] == min(l_slice):
            piv_lows.append(float(lows[i]))

    res_zones = [
        {"level": lvl, "touches": cnt}
        for lvl, cnt in cluster_levels([p for p in piv_highs if p >= last_close])[:top_n]
    ]
    sup_zones = [
        {"level": lvl, "touches": cnt}
        for lvl, cnt in cluster_levels([p for p in piv_lows if p <= last_close])[:top_n]
    ]
    # Sort nearest to LTP
    res_zones.sort(key=lambda x: x["level"])
    sup_zones.sort(key=lambda x: x["level"], reverse=True)
    return sup_zones, res_zones, round(last_close, 2)

def run_mtf_sr():
    results = {
        "symbol": SYMBOL,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "spot": None,
        "timeframes": {},
    }

    for tf_name, (interval, period, resample_rule, win, top_n) in TIMEFRAMES.items():
        try:
            df = yf.download(SYMBOL, period=period, interval=interval, progress=False, auto_adjust=False)
            if df.empty:
                continue
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            if resample_rule:
                df = df.resample(resample_rule).agg({
                    "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
                }).dropna()
            sup, res, spot = find_sr(df, window=win, top_n=top_n)
            if results["spot"] is None and spot is not None:
                results["spot"] = spot
            results["timeframes"][tf_name] = {"support": sup, "resistance": res}
        except Exception as e:
            results["timeframes"][tf_name] = {"error": str(e), "support": [], "resistance": []}

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results

def format_report(data: dict) -> str:
    lines = [f"📐 NIFTY MTF Support & Resistance (Spot: {data.get('spot')})"]
    for tf, info in data.get("timeframes", {}).items():
        s_str = ", ".join([f"{x['level']}({x['touches']})" for x in info.get("support", [])]) or "-"
        r_str = ", ".join([f"{x['level']}({x['touches']})" for x in info.get("resistance", [])]) or "-"
        lines.append(f"• {tf}: S [{s_str}] | R [{r_str}]")
    return "\n".join(lines)

if __name__ == "__main__":
    data = run_mtf_sr()
    print(format_report(data))
