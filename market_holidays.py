from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

# NSE Trading Holidays (2026 remaining + 2027 major holidays)
# Note: Update exact lunar/festival dates once NSE publishes official 2027 circular.
NSE_HOLIDAYS = {
    # 2026
    "2026-12-25",  # Christmas
    # 2027 (Fixed & major tentative dates)
    "2027-01-26",  # Republic Day
    "2027-03-26",  # Good Friday
    "2027-04-14",  # Dr. B.R. Ambedkar Jayanti
    "2027-05-01",  # Maharashtra Day (Saturday)
    "2027-08-15",  # Independence Day (Sunday)
    "2027-10-02",  # Mahatma Gandhi Jayanti (Saturday)
    "2027-12-25",  # Christmas (Saturday)
}

def is_market_open_day(dt: datetime | None = None) -> tuple[bool, str]:
    now = dt.astimezone(IST) if dt else datetime.now(IST)
    date_str = now.strftime("%Y-%m-%d")

    if now.weekday() >= 5:
        return False, f"Weekend ({now.strftime('%A')})"

    if date_str in NSE_HOLIDAYS:
        return False, f"NSE Holiday ({date_str})"

    return True, "Trading Day"

if __name__ == "__main__":
    ok, reason = is_market_open_day()
    print(f"Today: {reason} | Open={ok}")
