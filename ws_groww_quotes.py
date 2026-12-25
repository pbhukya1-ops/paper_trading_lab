from __future__ import annotations

import json
import os
import signal
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from growwapi import GrowwAPI, GrowwFeed

IST = timezone(timedelta(hours=5, minutes=30))
LOG_PATH = Path("logs/groww_ws_quotes.log")
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)


def load_groww_api() -> GrowwAPI:
    # 1) Try reusing existing GrowwBroker client if available
    try:
        from brokers.groww_broker import GrowwReadOnlyBroker
        broker = GrowwReadOnlyBroker.from_env()
        broker.get_quote("NIFTY")  # trigger lazy GrowwAPI init
        for attr in ("client", "groww", "_client", "_groww", "api", "_api"):
            obj = getattr(broker, attr, None)
            if isinstance(obj, GrowwAPI):
                return obj
        # Fallback: scan all instance attributes for GrowwAPI
        for obj in vars(broker).values():
            if isinstance(obj, GrowwAPI):
                return obj
    except Exception as exc:
        print(f"GrowwReadOnlyBroker load note: {exc}")

    # 2) Fallback: read token from environment / .env
    token = os.getenv("GROWW_ACCESS_TOKEN") or os.getenv("GROWW_API_TOKEN")
    if not token and Path(".env").exists():
        for line in Path(".env").read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k in ("GROWW_ACCESS_TOKEN", "GROWW_API_TOKEN") and v:
                token = v
                break
    if not token:
        raise RuntimeError("GrowwAPI client or GROWW_ACCESS_TOKEN not found.")
    return GrowwAPI(token)


def write_jsonl(payload: dict) -> None:
    payload["ts_ist"] = datetime.now(IST).isoformat(timespec="seconds")
    with LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload) + "\n")


def main() -> None:
    groww = load_groww_api()
    feed = GrowwFeed(groww)
    stop_event = threading.Event()

    def handle_stop(signum, frame):
        stop_event.set()

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    # Instrument tokens: NIFTY (index) & RELIANCE (cash equity)
    nifty_instruments = [
        {"exchange": GrowwAPI.EXCHANGE_NSE, "segment": GrowwAPI.SEGMENT_CASH, "exchange_token": "NIFTY"}
    ]
    reliance_instruments = [
        {"exchange": GrowwAPI.EXCHANGE_NSE, "segment": GrowwAPI.SEGMENT_CASH, "exchange_token": "2885"}
    ]

    def on_data(meta=None):
        try:
            idx = feed.get_index_value() or {}
            ltp = feed.get_ltp() or {}
            write_jsonl({"event": "ws_tick", "index_value": idx, "ltp": ltp})
        except Exception as exc:
            write_jsonl({"event": "ws_error", "error": str(exc)})

    print("Subscribing to NIFTY index value and RELIANCE LTP via GrowwFeed...")
    feed.subscribe_index_value(nifty_instruments, on_data_received=on_data)
    feed.subscribe_ltp(reliance_instruments, on_data_received=on_data)

    # Run feed.consume() in a daemon thread so main loop can handle signals cleanly
    t = threading.Thread(target=feed.consume, daemon=True)
    t.start()

    print(f"GrowwFeed WebSocket active. Logging to {LOG_PATH} (Ctrl+C to stop)")
    try:
        while not stop_event.is_set():
            time.sleep(1.0)
    finally:
        try:
            feed.unsubscribe_index_value(nifty_instruments)
            feed.unsubscribe_ltp(reliance_instruments)
        except Exception:
            pass
        print("GrowwFeed WebSocket stopped.")


if __name__ == "__main__":
    main()
