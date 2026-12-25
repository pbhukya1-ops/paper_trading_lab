import os
import urllib.parse
import urllib.request


def send_telegram_alert(message: str) -> bool:
    """Send a Telegram message using TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from env."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False

    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except Exception as exc:
        print(f"[TELEGRAM] alert skip: {exc}")
        return False


if __name__ == "__main__":
    ok = send_telegram_alert("✅ paper_trading_lab: Telegram alerts ready!")
    print(f"Alert sent: {ok} (Set TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID in .env to enable)")
