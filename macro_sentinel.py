import os
import json
from datetime import datetime
import yfinance as yf

# Risk Thresholds (Dec 2026 Market Conditions prakaram)
THRESHOLDS = {
    "brent_crude_warn": 88.0,
    "brent_crude_high": 92.0,
    "usdinr_warn": 92.50,
    "usdinr_high": 93.20,
    "us10y_warn": 4.90,
    "dxy_warn": 105.5,
    "vix_warn": 15.0,
    "vix_high": 18.0,
}

# Upcoming High-Impact Domestic / Global Events (Manual Update / Calendar)
EVENT_CALENDAR = {
    "2026-12-28": ["India IIP Data (4:00 PM IST)", "Low Year-End Holiday Volumes"],
    "2026-12-29": ["NIFTY Monthly/Weekly Expiry", "FOMC Minutes Watch"],
    "2026-12-31": ["US Weekly Jobless Claims (7:00 PM IST)", "Dec Auto Sales Preview"],
}

TICKERS = {
    "brent": "BZ=F",      # Brent Crude Oil
    "usdinr": "INR=X",    # USD/INR
    "us10y": "^TNX",      # US 10-Year Treasury Yield
    "dxy": "DX-Y.NYB",    # US Dollar Index
    "gold": "GC=F",       # Gold Futures
    "vix": "^INDIAVIX",   # India VIX
}

def _latest_price(symbol: str):
    try:
        t = yf.Ticker(symbol)
        hist = t.history(period="5d")
        if hist is not None and not hist.empty:
            return round(float(hist["Close"].iloc[-1]), 2)
    except Exception:
        return None
    return None

def get_macro_snapshot() -> dict:
    data = {k: _latest_price(sym) for k, sym in TICKERS.items()}
    today = datetime.now().strftime("%Y-%m-%d")
    events = EVENT_CALENDAR.get(today, [])
    
    # Risk Scoring (0 = Calm, 100 = Extreme Risk)
    risk_score = 0
    flags = []

    brent = data.get("brent")
    if brent is not None:
        if brent >= THRESHOLDS["brent_crude_high"]:
            risk_score += 30
            flags.append(f"HIGH CRUDE (${brent}) - OMC/Paints/Aviation Pressure")
        elif brent >= THRESHOLDS["brent_crude_warn"]:
            risk_score += 15
            flags.append(f"ELEVATED CRUDE (${brent}) - Watch Hormuz News")

    usdinr = data.get("usdinr")
    if usdinr is not None:
        if usdinr >= THRESHOLDS["usdinr_high"]:
            risk_score += 25
            flags.append(f"WEAK RUPEE (₹{usdinr}) - FII Outflow Risk")
        elif usdinr >= THRESHOLDS["usdinr_warn"]:
            risk_score += 10
            flags.append(f"RUPEE PRESSURE (₹{usdinr})")

    us10y = data.get("us10y")
    if us10y is not None and us10y >= THRESHOLDS["us10y_warn"]:
        risk_score += 15
        flags.append(f"HIGH US 10Y YIELD ({us10y}%)")

    dxy = data.get("dxy")
    if dxy is not None and dxy >= THRESHOLDS["dxy_warn"]:
        risk_score += 10
        flags.append(f"STRONG DXY ({dxy})")

    vix = data.get("vix")
    if vix is not None:
        if vix >= THRESHOLDS["vix_high"]:
            risk_score += 20
            flags.append(f"HIGH INDIA VIX ({vix}) - Wide SL Needed")
        elif vix >= THRESHOLDS["vix_warn"]:
            risk_score += 10
            flags.append(f"RISING VIX ({vix})")

    # Determine Trading Mode / Bias
    if risk_score >= 60:
        regime = "DEFENSIVE"
        size_multiplier = 0.5  # Half lot size / strict SL
    elif risk_score >= 30:
        regime = "CAUTIOUS"
        size_multiplier = 0.75
    else:
        regime = "NORMAL"
        size_multiplier = 1.0

    # Manual Geopolitical Flag from .env (Example: GEO_RISK=1 for Iran/Cuba escalation)
    geo_risk = os.getenv("GEO_RISK", "0") == "1"
    if geo_risk:
        risk_score = min(100, risk_score + 25)
        flags.append("MANUAL GEO_RISK=1 ACTIVE (War/Escalation)")
        regime = "DEFENSIVE"
        size_multiplier = 0.5

    return {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "data": data,
        "risk_score": risk_score,
        "regime": regime,
        "size_multiplier": size_multiplier,
        "flags": flags,
        "events_today": events,
    }

def format_telegram_brief(snap: dict) -> str:
    d = snap["data"]
    lines = [
        f"🌍 *PRE-MARKET MACRO BRIEF* ({snap['timestamp']})",
        f"Regime: *{snap['regime']}* | Risk Score: *{snap['risk_score']}/100*",
        f"Suggested Size Multiplier: *{snap['size_multiplier']}x*",
        "",
        f"• Brent Crude: `${d.get('brent')}`",
        f"• USD/INR: `₹{d.get('usdinr')}`",
        f"• US 10Y Yield: `{d.get('us10y')}%`",
        f"• DXY: `{d.get('dxy')}` | Gold: `${d.get('gold')}`",
        f"• India VIX: `{d.get('vix')}`",
    ]
    if snap["flags"]:
        lines.append("\n⚠️ *Risk Flags:*")
        for f in snap["flags"]:
            lines.append(f"  - {f}")
    if snap["events_today"]:
        lines.append("\n📅 *Events Today:*")
        for e in snap["events_today"]:
            lines.append(f"  - {e}")
    return "\n".join(lines)

if __name__ == "__main__":
    snapshot = get_macro_snapshot()
    os.makedirs("logs", exist_ok=True)
    with open("logs/macro_state.json", "w") as f:
        json.dump(snapshot, f, indent=2)
    print(format_telegram_brief(snapshot))
