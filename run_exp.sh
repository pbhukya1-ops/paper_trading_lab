#!/usr/bin/env bash
set -euo pipefail

CSV_PATH="${1:-/data/data/com.termux/files/home/paper_trading_lab/data/nifty_5m_sample.csv}"
SL="${2:-25.0}"
TP="${3:-37.5}"
MAX_TR="${4:-3}"
MAX_LOSS="${5:-75.0}"
LOT="${LOT_SIZE:-1}"
START_T="${ENTRY_START:-09:15}"
END_T="${ENTRY_END:-15:30}"

SL_TAG="${SL//./_}"
TP_TAG="${TP//./_}"
DEFAULT_LOG="/data/data/com.termux/files/home/paper_trading_lab/logs/exp_${SL_TAG}_${TP_TAG}.csv"
LOG_FILE="${TRADE_LOG_PATH:-$DEFAULT_LOG}"

mkdir -p "$(dirname "$LOG_FILE")"

echo "=== Experiment: SL=$SL TP=$TP MAX_TR=$MAX_TR MAX_LOSS=$MAX_LOSS ==="
echo "CSV : $CSV_PATH"
echo "LOG : $LOG_FILE"

CANDLES_CSV="$CSV_PATH" \
LOT_SIZE="$LOT" \
STOP_OFFSET="$SL" \
TARGET_OFFSET="$TP" \
MAX_TRADES_PER_DAY="$MAX_TR" \
MAX_DAILY_LOSS="$MAX_LOSS" \
ENTRY_START="$START_T" \
ENTRY_END="$END_T" \
TRADE_LOG_PATH="$LOG_FILE" \
PYTHONPATH="/data/data/com.termux/files/home/paper_trading_lab" \
python3 /data/data/com.termux/files/home/paper_trading_lab/run_tuned_backtest.py | tail -n 5

TRADE_LOG_PATH="$LOG_FILE" \
PYTHONPATH="/data/data/com.termux/files/home/paper_trading_lab" \
python3 /data/data/com.termux/files/home/paper_trading_lab/summarize_logs.py
