import time
import os
import requests

def send_telegram_alert(msg: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": msg},
            timeout=5,
        )
    except Exception:
        pass

def get_valid_ltp(fetch_fn, symbol: str, retries: int = 3, delay: float = 2.0):
    """
    fetch_fn() should return a numeric LTP (float/int) or None.
    Returns valid float > 0.0, else None after retries + Telegram warning.
    """
    last_val = None
    for attempt in range(1, retries + 1):
        try:
            val = fetch_fn()
            if val is not None and float(val) > 0.0:
                return float(val)
            last_val = val
        except Exception as e:
            last_val = f"ERR:{e}"
        if attempt < retries:
            time.sleep(delay)

    send_telegram_alert(f"⚠️ SKIPPED: Invalid LTP={last_val} for {symbol}")
    return None
