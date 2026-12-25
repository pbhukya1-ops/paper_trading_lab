import os
import pyotp
from growwapi import GrowwAPI

if os.path.exists(".env"):
    for line in open(".env", encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

api_key = os.environ["GROWW_TOTP_TOKEN"]
totp_secret = os.environ["GROWW_TOTP_SECRET"]

totp = pyotp.TOTP(totp_secret).now()
access_token = GrowwAPI.get_access_token(api_key=api_key, totp=totp)
groww = GrowwAPI(access_token)

for sym, seg in [("NIFTY", groww.SEGMENT_CASH), ("RELIANCE", groww.SEGMENT_CASH)]:
    try:
        q = groww.get_quote(
            exchange=groww.EXCHANGE_NSE,
            segment=seg,
            trading_symbol=sym,
        )
        print(f"QUOTE_OK {sym}:", q)
    except Exception as e:
        print(f"QUOTE_ERR {sym}: {type(e).__name__}: {e}")
