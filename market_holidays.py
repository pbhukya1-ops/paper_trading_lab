from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

# NSE Trading Holidays (2026 remaining + common 2027 holidays)
NSE_HOLIDAYS = {
    "2026-12-25",  # Christmas
}

def is_market_open_day(dt: datetime | None = None) -> tuple[bool, str]:
    now = dt.astimezone(IST) if dt else datetime.now(IST)
    date_str = now.strftime("%Y-%m-%d")

    # Saturday (5) or Sunday (6)
    if now.weekday() >= 5:
        return False, f"Weekend ({now.strftime('%A')})"

    if date_str in NSE_HOLIDAYS:
        return False, f"NSE Holiday ({date_str})"

    return True, "Trading Day"

if __name__ == "__main__":
    ok, reason = is_market_open_day()
    print(f"Today: {reason} | Open={ok}")
