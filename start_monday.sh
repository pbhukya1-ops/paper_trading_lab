#!/usr/bin/env bash
set -e
cd ~/paper_trading_lab

# 1. Keep Termux awake on Android
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock || true

# 2. Load secrets (.env)
set -a && source .env && set +a

# Option prices before the open are yesterday's: wait for 09:20 IST
while [ "$(TZ=Asia/Kolkata date +%H%M)" -lt 0920 ]; do
  echo "[WAIT] market data kosam 09:20 varaku aaguthunna..."
  sleep 60
done

# 3. Run Macro Sentinel
python3 macro_sentinel.py || true
python3 mtf_sr_engine.py || true
python3 plot_mtf_sr.py || true

# 4. Ensure Groww token is valid/refreshed before options snapshot
python3 -c 'import os; from pathlib import Path; from brokers.token_manager import resolve_groww_token; p = Path(".env"); resolve_groww_token(env=os.environ, env_path=p, force_refresh=True); print("[AUTH] Pre-snapshot token refreshed!")' || true
set -a && source .env && set +a

# 5. Log options algos snapshot & run live poller
python3 track_options_algos.py || true
ACTIVE_STRATEGY="${ACTIVE_STRATEGY:-breakout_orb}" MTF_MODE="${MTF_MODE:-adaptive}" MAX_TRADES_PER_DAY="${MAX_TRADES_PER_DAY:-3}" MAX_DAILY_LOSS="${MAX_DAILY_LOSS:-3000.0}" MAX_CONSEC_LOSSES="${MAX_CONSEC_LOSSES:-2}" SL_COOLDOWN_MINUTES="${SL_COOLDOWN_MINUTES:-15}" USE_STRATEGY_SLTP="${USE_STRATEGY_SLTP:-1}" ENTRY_END="${ENTRY_END:-13:30}" OPTION_TRACK="${OPTION_TRACK:-1}" POLL_MAX_CYCLES=8000 python3 run_live_poller.py

# 6. Send EOD Telegram summary after session ends
python3 calc_algos_pnl.py || true
python3 eod_telegram_summary.py || true
python3 strategy_metrics.py || true
python3 log_rotate.py || true
