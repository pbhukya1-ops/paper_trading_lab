#!/usr/bin/env bash
python3 macro_sentinel.py
set -e
cd ~/paper_trading_lab

# 1. Keep Termux awake on Android
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock || true

# 2. Load secrets (.env)
set -a && source .env && set +a

# 3. Log options algos snapshot & run live poller
python3 track_options_algos.py || true
POLL_MAX_CYCLES=8000 python3 run_live_poller.py

# 4. Send EOD Telegram summary after session ends
python3 calc_algos_pnl.py || true
python3 eod_telegram_summary.py || true
