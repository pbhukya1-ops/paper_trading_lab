import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, "/data/data/com.termux/files/home/paper_trading_lab")

from growwapi import GrowwAPI
from app.paper_engine import PaperEngine
from brokers.paper_bridge import RealPaperEngineBridge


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


def parse_groww_candle(row: list, symbol: str, interval: str) -> dict:
    ts_raw = row[0]
    ts = datetime.fromisoformat(ts_raw) if isinstance(ts_raw, str) else ts_raw
    return {
        "symbol": symbol,
        "interval": interval,
        "timestamp": ts,
        "open": float(row[1]),
        "high": float(row[2]),
        "low": float(row[3]),
        "close": float(row[4]),
    }


env = load_env("/data/data/com.termux/files/home/paper_trading_lab/.env")
token = env.get("GROWW_ACCESS_TOKEN") or env.get("GROWW_API_KEY") or ""
if not token or "REAL_TOKEN_HERE" in token or "your_" in token:
    raise RuntimeError(".env ఫైల్‌లో GROWW_ACCESS_TOKEN నిజమైన టోకెన్‌తో నింపండి.")

api = GrowwAPI(token)
end_dt = datetime.now()
start_dt = end_dt - timedelta(days=5)

resp = api.get_historical_candles(
    exchange=api.EXCHANGE_NSE,
    segment=api.SEGMENT_CASH,
    groww_symbol="NSE-NIFTY",
    start_time=start_dt.strftime("%Y-%m-%d %H:%M:%S"),
    end_time=end_dt.strftime("%Y-%m-%d %H:%M:%S"),
    candle_interval=api.CANDLE_INTERVAL_MIN_5,
)

raw_candles = resp.get("candles", []) if isinstance(resp, dict) else []
print("Total candles fetched:", len(raw_candles))
if not raw_candles:
    raise RuntimeError("ఎటువంటి క్యాండిల్స్ రాలేదు.")

candles = [parse_groww_candle(r, "NSE-NIFTY", "5m") for r in raw_candles]
first_close = candles[0]["close"]

engine = PaperEngine()
bridge = RealPaperEngineBridge(
    engine=engine,
    entry_level=first_close - 10.0,
    stop_offset=25.0,
    target_offset=50.0,
)

for c in candles:
    bridge.handle_candle(c)

if engine.current_position is not None:
    last_c = candles[-1]
    closed_trade = engine.close_position(exit_price=last_c["close"], exit_time=last_c["timestamp"])
    print(f"[{last_c['timestamp']}] FORCE_CLOSED at end exit={last_c['close']} pnl={closed_trade.realized_pnl}")

print("FINAL account_snapshot:", engine.account_snapshot)
print("TRADE history count:", len(engine.trade_history))
