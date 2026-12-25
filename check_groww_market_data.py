import os
import sys

sys.path.insert(0, "/data/data/com.termux/files/home/paper_trading_lab")

try:
    from growwapi import GrowwAPI
except Exception as e:
    print("GrowwAPI import failed:", e)
    raise SystemExit(1)

api_key = os.getenv("GROWW_API_KEY", "").strip()
api_secret = os.getenv("GROWW_API_SECRET", "").strip()
access_token = os.getenv("GROWW_ACCESS_TOKEN", "").strip()

if access_token:
    groww = GrowwAPI(access_token)
elif api_key and api_secret:
    token = GrowwAPI.get_access_token(api_key=api_key, secret=api_secret)
    groww = GrowwAPI(token)
else:
    print("Set GROWW_ACCESS_TOKEN or GROWW_API_KEY + GROWW_API_SECRET first.")
    raise SystemExit(1)

symbol = os.getenv("GROWW_SYMBOL", "NIFTY")
exchange = os.getenv("GROWW_EXCHANGE", "NSE")
segment = os.getenv("GROWW_SEGMENT", "CASH")

for name, fn in [
    ("get_ltp", lambda: groww.get_ltp(exchange_trading_symbols=f"{exchange}_{symbol}", segment=segment)),
    ("get_quote", lambda: groww.get_quote(exchange=exchange, segment=segment, trading_symbol=symbol)),
    ("get_ohlc", lambda: groww.get_ohlc(exchange_trading_symbols=(f"{exchange}_{symbol}",), segment=segment)),
]:
    try:
        res = fn()
        print(f"[OK] {name}:", str(res)[:220])
    except Exception as err:
        print(f"[ERR] {name}: {type(err).__name__}: {err}")
