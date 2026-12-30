import json
from pathlib import Path
import pandas as pd
import yfinance as yf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

LEVELS_JSON = Path("logs/mtf_sr_levels.json")
OUT_PNG = Path("logs/mtf_sr_chart.png")
SYMBOL = "^NSEI"

def draw_chart():
    if not LEVELS_JSON.exists():
        print("No logs/mtf_sr_levels.json found. Run mtf_sr_engine.py first.")
        return

    data = json.loads(LEVELS_JSON.read_text(encoding="utf-8"))
    tfs_to_plot = [
        ("1D",  "1d",  "6mo", "NIFTY 1D (Daily Zones)"),
        ("1H",  "1h",  "1mo", "NIFTY 1H (Intraday Trend)"),
        ("15m", "15m", "5d",  "NIFTY 15m (Entry/Exit Zones)"),
    ]

    fig, axes = plt.subplots(3, 1, figsize=(11, 12))
    fig.patch.set_facecolor("#111418")

    for ax, (tf_key, interval, period, title) in zip(axes, tfs_to_plot):
        ax.set_facecolor("#181c22")
        df = yf.download(SYMBOL, period=period, interval=interval, progress=False, auto_adjust=False)
        if df.empty:
            ax.set_title(f"{title} - No Data", color="white")
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        closes = df["Close"].values
        x = range(len(closes))
        ax.plot(x, closes, color="#4da6ff", linewidth=1.6, label="Close")

        info = data.get("timeframes", {}).get(tf_key, {})
        for s in info.get("support", []):
            lvl = s["level"]
            ax.axhline(lvl, color="#00e676", linestyle="--", linewidth=1.1, alpha=0.85)
            ax.text(len(closes) - 1, lvl, f" S {lvl}", color="#00e676", fontsize=8, va="bottom")

        for r in info.get("resistance", []):
            lvl = r["level"]
            ax.axhline(lvl, color="#ff5252", linestyle="--", linewidth=1.1, alpha=0.85)
            ax.text(len(closes) - 1, lvl, f" R {lvl}", color="#ff5252", fontsize=8, va="top")

        ax.set_title(f"{title} | Spot: {data.get('spot')}", color="white", fontsize=11, pad=8)
        ax.tick_params(colors="#b0bec5", labelsize=8)
        ax.grid(color="#2c333d", linestyle=":", linewidth=0.6)

    plt.tight_layout()
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(OUT_PNG, dpi=130, facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"OK: Saved chart to {OUT_PNG}")

if __name__ == "__main__":
    draw_chart()
