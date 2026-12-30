import time
from datetime import datetime
from ltp_guard import send_telegram_alert

class NetworkBackoff:
    def __init__(self, schedule=(5, 10, 30, 60)):
        self.schedule = list(schedule)
        self.idx = 0

    def wait_next(self, err_msg: str = ""):
        delay = self.schedule[min(self.idx, len(self.schedule) - 1)]
        self.idx += 1
        print(f"[NET] Drop detected ({err_msg}). Retrying in {delay}s...")
        time.sleep(delay)

    def reset(self):
        self.idx = 0

class StaleDataMonitor:
    def __init__(self, stale_minutes: int = 10):
        self.stale_sec = stale_minutes * 60
        self.last_candle_wall_ts = time.time()
        self.alert_sent = False

    def mark_candle(self):
        self.last_candle_wall_ts = time.time()
        self.alert_sent = False

    def check(self):
        now = datetime.now()
        hhmm = now.hour * 100 + now.minute
        if not (915 <= hhmm <= 1530):
            return
        gap = time.time() - self.last_candle_wall_ts
        if gap >= self.stale_sec and not self.alert_sent:
            mins = int(gap // 60)
            send_telegram_alert(f"⚠️ DATA STALE: No new 5m candle for {mins} min!")
            self.alert_sent = True
