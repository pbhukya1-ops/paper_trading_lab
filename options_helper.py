import os
from datetime import datetime
import pandas as pd

CACHE_PATH = os.path.join("logs", "instruments_cache.csv")


def load_instruments_daily(groww, force_refresh: bool = False) -> pd.DataFrame:
    """
    రోజుకి ఒక్కసారి మాత్రమే Groww instruments CSV ను డౌన్‌లోడ్ చేసి
    logs/instruments_cache.csv గా లోకల్‌లో సేవ్ చేస్తుంది (API రేట్ లిమిట్స్ సేవ్ చేయడానికి).
    """
    os.makedirs("logs", exist_ok=True)
    today_str = datetime.now().strftime("%Y-%m-%d")

    if not force_refresh and os.path.exists(CACHE_PATH):
        mtime_str = datetime.fromtimestamp(os.path.getmtime(CACHE_PATH)).strftime("%Y-%m-%d")
        if mtime_str == today_str:
            return pd.read_csv(CACHE_PATH, low_memory=False)

    df = groww.get_all_instruments()
    df.to_csv(CACHE_PATH, index=False)
    return df


def find_atm_option(
    df: pd.DataFrame,
    spot_price: float,
    option_type: str = "CE",
    underlying: str = "NIFTY",
    expiry_date: str | None = None,
) -> dict | None:
    """
    NIFTY స్పాట్ ధర ఆధారంగా సమీప (nearest) expiry మరియు ATM strike ను కనుగొని,
    trading_symbol, groww_symbol, lot_size మొదలైన వివరాలను రిటర్న్ చేస్తుంది.
    """
    opt_type = option_type.upper()
    if opt_type not in ("CE", "PE"):
        raise ValueError("option_type must be 'CE' or 'PE'")

    # FNO & NIFTY CE/PE మాత్రమే ఫిల్టర్ చేయడం
    sub = df[
        (df["segment"].astype(str).str.upper() == "FNO")
        & (df["underlying_symbol"].astype(str).str.upper() == underlying.upper())
        & (df["instrument_type"].astype(str).str.upper() == opt_type)
    ].copy()

    if sub.empty:
        return None

    # expiry_date ఇవ్వకపోతే, నేటి లేదా తర్వాతి సమీప expiry ని ఎంచుకోవడం
    sub["expiry_dt"] = pd.to_datetime(sub["expiry_date"], errors="coerce")
    sub = sub.dropna(subset=["expiry_dt"])

    if expiry_date:
        target_dt = pd.to_datetime(expiry_date)
        sub = sub[sub["expiry_dt"] == target_dt]
    else:
        today = pd.Timestamp.now().normalize()
        future_expiries = sub[sub["expiry_dt"] >= today]["expiry_dt"].sort_values().unique()
        if len(future_expiries) == 0:
            return None
        nearest_expiry = future_expiries[0]
        sub = sub[sub["expiry_dt"] == nearest_expiry]

    if sub.empty:
        return None

    # స్పాట్ ధరకు అత్యంత దగ్గరగా ఉన్న strike_price (ATM)
    sub["strike_num"] = pd.to_numeric(sub["strike_price"], errors="coerce")
    sub = sub.dropna(subset=["strike_num"])
    if sub.empty:
        return None

    sub["diff"] = (sub["strike_num"] - float(spot_price)).abs()
    best = sub.sort_values("diff").iloc[0]

    return {
        "exchange": str(best.get("exchange", "NSE")),
        "segment": str(best.get("segment", "FNO")),
        "exchange_token": str(best.get("exchange_token", "")),
        "trading_symbol": str(best["trading_symbol"]),
        "groww_symbol": str(best["groww_symbol"]),
        "option_type": opt_type,
        "strike_price": float(best["strike_num"]),
        "expiry_date": str(best["expiry_date"]),
        "lot_size": int(float(best.get("lot_size", 1))),
        "tick_size": float(best.get("tick_size", 0.05)),
        "buy_allowed": bool(best.get("buy_allowed", True)),
        "sell_allowed": bool(best.get("sell_allowed", True)),
    }


def get_option_ltp(groww, opt_info: dict) -> float | None:
    """
    సెలెక్ట్ చేసిన ATM option యొక్క లైవ్ LTP ను పొందుతుంది.
    """
    if isinstance(opt_info, str):
        opt_info = {"exchange": "NSE", "segment": "FNO", "trading_symbol": opt_info}
    symbol_key = f"{opt_info['exchange']}_{opt_info['trading_symbol']}"
    resp = groww.get_ltp(
        exchange_trading_symbols=symbol_key,
        segment=opt_info["segment"],
    )
    if isinstance(resp, dict):
        if "ltp" in resp:
            return float(resp["ltp"])
        if symbol_key in resp:
            val = resp[symbol_key]
            if isinstance(val, (int, float)):
                return float(val)
            if isinstance(val, dict):
                return float(val.get("ltp", 0.0))
    return None


if __name__ == "__main__":
    # టెస్ట్ రన్ ఉదాహరణ:
    # మీ token_manager.py తో GrowwAPI కనెక్ట్ చేసి దీనిని టెస్ట్ చేయవచ్చు.
    print("options_helper.py ready. Import load_instruments_daily, find_atm_option, get_option_ltp.")
