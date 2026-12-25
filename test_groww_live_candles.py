import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, "/data/data/com.termux/files/home/paper_trading_lab")

from growwapi import GrowwAPI


def load_env(path: str) -> dict:
    env = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


env = load_env("/data/data/com.termux/files/home/paper_trading_lab/.env")
token = env.get("GROWW_ACCESS_TOKEN") or env.get("GROWW_API_KEY") or ""

if not token or "REAL_TOKEN_HERE" in token or "your_" in token:
    raise RuntimeError(".env ఫైల్‌లో GROWW_ACCESS_TOKEN నిజమైన టోకెన్‌తో నింపండి.")

api = GrowwAPI(token)
print("GrowwAPI initialized successfully.")

end_dt = datetime.now()
start_dt = end_dt - timedelta(days=5)

for sym in ["NSE-NIFTY", "NIFTY"]:
    try:
        resp = api.get_historical_candles(
            exchange=api.EXCHANGE_NSE,
            segment=api.SEGMENT_CASH,
            groww_symbol=sym,
            start_time=start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            end_time=end_dt.strftime("%Y-%m-%d %H:%M:%S"),
            candle_interval=api.CANDLE_INTERVAL_MIN_5,
        )
        print(f"SUCCESS with groww_symbol={sym!r}")
        print("Response type:", type(resp))
        print("Response sample:", str(resp)[:500])
        break
    except Exception as exc:
        print(f"Failed with groww_symbol={sym!r}: {type(exc).__name__}: {exc}")
