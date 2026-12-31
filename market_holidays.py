from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

# NSE Trading Holidays (2026 remaining + full 2027 list)
NSE_HOLIDAYS = {
    # 2026
    "2026-12-25",  # Christmas
    # 2027 weekday holidays, NSE circular NSE/FAOP/78112 dated 22-Dec-2026
    "2027-01-26", "2027-03-10", "2027-03-22", "2027-03-26", "2027-04-14",
    "2027-04-15", "2027-04-19", "2027-05-17", "2027-06-16", "2027-10-29",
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
