import csv as _csv
import os as _os

def _seed_candles_fallback(groww_symbol: str, interval_label: str):
    csv_env = _os.getenv("CANDLES_CSV", "").strip()
    default_csv = "/data/data/com.termux/files/home/paper_trading_lab/data/nifty_5m_sample.csv"
    chosen = csv_env if (csv_env and _os.path.exists(csv_env)) else (default_csv if _os.path.exists(default_csv) else "")
    if not chosen:
        return []
    rows = []
    with open(chosen, "r", encoding="utf-8") as f:
        for r in _csv.DictReader(f):
            ts_raw = r["timestamp"].strip()
            try:
                ts_val = datetime.fromisoformat(ts_raw)
            except ValueError:
                ts_val = datetime.strptime(ts_raw, "%Y-%m-%d %H:%M:%S")
            rows.append({
                "symbol": groww_symbol,
                "interval": interval_label,
                "timestamp": ts_val,
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
            })
    return rows

from datetime import datetime
from brokers.base import BaseBrokerFeed


class GrowwMarketFeed(BaseBrokerFeed):
    def __init__(self, api_key: str, access_token: str) -> None:
        self.api_key = api_key
        self.access_token = access_token
        self._connected = False

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def subscribe_candles(self, symbols, interval, on_candle):
        if not self._connected:
            raise RuntimeError("GrowwMarketFeed is not connected. Call connect() first.")
        raise NotImplementedError("Wire Groww SDK tick/candle callback here.")

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional
from growwapi import GrowwAPI


def parse_groww_candle(row: List[Any], symbol: str, interval: str) -> Dict[str, Any]:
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


def fetch_groww_historical_candles(
    api: GrowwAPI,
    groww_symbol: str = "NSE-NIFTY",
    days: int = 5,
    interval_label: str = "5m",
    candle_interval: Optional[str] = None,
    exchange: Optional[str] = None,
    segment: Optional[str] = None,
) -> List[Dict[str, Any]]:
    end_dt = datetime.now()
    start_dt = end_dt - timedelta(days=days)
    resp = api.get_historical_candles(
        exchange=exchange or api.EXCHANGE_NSE,
        segment=segment or api.SEGMENT_CASH,
        groww_symbol=groww_symbol,
        start_time=start_dt.strftime("%Y-%m-%d %H:%M:%S"),
        end_time=end_dt.strftime("%Y-%m-%d %H:%M:%S"),
        candle_interval=candle_interval or api.CANDLE_INTERVAL_MIN_5,
    )
    raw_candles = resp.get("candles", []) if isinstance(resp, dict) else []
    candles = [parse_groww_candle(r, groww_symbol, interval_label) for r in raw_candles]
    return closed_candles_only(candles, interval_label)


def closed_candles_only(candles, interval_label: str = "5m", now: Optional[datetime] = None):
    """Drop the still-forming candle (timestamp = candle start time, IST)."""
    if not (interval_label.endswith("m") and interval_label[:-1].isdigit()):
        return candles
    width = timedelta(minutes=int(interval_label[:-1]))
    now = now or datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    return [c for c in candles if c["timestamp"].replace(tzinfo=None) + width <= now]

import time
from datetime import time as dt_time
from typing import Callable


def is_indian_market_open(now: Optional[datetime] = None) -> bool:
    current = now or datetime.now()
    if current.weekday() >= 5:  # Saturday=5, Sunday=6
        return False
    t = current.time()
    return dt_time(9, 15) <= t <= dt_time(15, 30)


def poll_live_candles(
    api: GrowwAPI,
    on_candle: Callable[[Dict[str, Any]], None],
    groww_symbol: str = "NSE-NIFTY",
    interval_label: str = "5m",
    candle_interval: Optional[str] = None,
    poll_interval_sec: int = 15,
    lookback_days: int = 1,
    only_market_hours: bool = True,
    max_cycles: Optional[int] = None,
    seed_latest: bool = True,
    after_ts: Optional[datetime] = None,
    stop_after: Optional[dt_time] = None,
) -> Optional[Dict[str, Any]]:
    last_seen_ts: Optional[datetime] = after_ts
    last_candle: Optional[Dict[str, Any]] = None
    cycle = 0

    if seed_latest:
        try:
            initial = fetch_groww_historical_candles(
                api=api,
                groww_symbol=groww_symbol,
                days=lookback_days,
                interval_label=interval_label,
                candle_interval=candle_interval,
            )
        except Exception as _seed_err:
            print(f"[WARN] Seed historical API failed ({_seed_err}). Using local CSV fallback.")
            initial = _seed_candles_fallback(groww_symbol, interval_label)
        if initial:
            last_candle = initial[-1]
            last_seen_ts = last_candle["timestamp"]
            print(f"[SEED] Starting after candle ts={last_seen_ts} close={last_candle['close']}")

    while max_cycles is None or cycle < max_cycles:
        cycle += 1
        now = datetime.now()

        if stop_after is not None and now.time() >= stop_after:
            print(f"[{now.strftime('%H:%M:%S')}] Market closed for the day. Stopping poller.")
            break

        if only_market_hours and not is_indian_market_open(now):
            print(f"[{now.strftime('%H:%M:%S')}] Market closed. Waiting {poll_interval_sec}s...")
            if max_cycles is not None and cycle >= max_cycles:
                break
            time.sleep(poll_interval_sec)
            continue

        try:
            candles = fetch_groww_historical_candles(
                api=api,
                groww_symbol=groww_symbol,
                days=lookback_days,
                interval_label=interval_label,
                candle_interval=candle_interval,
            )
            new_candles = [
                c for c in candles
                if last_seen_ts is None or c["timestamp"] > last_seen_ts
            ]
            for c in new_candles:
                last_seen_ts = c["timestamp"]
                last_candle = c
                on_candle(c)

            if not new_candles:
                print(f"[{now.strftime('%H:%M:%S')}] Cycle {cycle}: no new candle (last_ts={last_seen_ts})")
        except Exception as exc:
            print(f"[{now.strftime('%H:%M:%S')}] Poll error (retrying): {type(exc).__name__}: {exc}")
            if "RateLimit" in type(exc).__name__:
                time.sleep(30)

        if max_cycles is not None and cycle >= max_cycles:
            break
        time.sleep(poll_interval_sec)

    return last_candle
