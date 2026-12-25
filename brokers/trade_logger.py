import csv
import os
from datetime import datetime
from typing import Any, Dict, Optional


class TradeLogger:
    """
    పేపర్ ట్రేడింగ్ ఈవెంట్‌లను CSV ఫైల్‌లో సేవ్ చేసే హెల్పర్.
    """

    FIELDNAMES = [
        "logged_at",
        "mode",
        "event",
        "symbol",
        "side",
        "qty",
        "entry_price",
        "exit_price",
        "sl",
        "tp",
        "pnl",
        "candle_ts",
        "capital",
        "realized_pnl",
        "completed_trades",
        "note",
    ]

    def __init__(self, csv_path: str, mode: str = "backtest") -> None:
        self.csv_path = csv_path
        self.mode = mode
        os.makedirs(os.path.dirname(os.path.abspath(self.csv_path)), exist_ok=True)
        self._ensure_header()

    def _ensure_header(self) -> None:
        if not os.path.exists(self.csv_path) or os.path.getsize(self.csv_path) == 0:
            with open(self.csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=self.FIELDNAMES)
                writer.writeheader()

    def log_event(
        self,
        event: str,
        symbol: str = "NSE-NIFTY",
        side: str = "BUY",
        qty: Optional[int] = None,
        entry_price: Optional[float] = None,
        exit_price: Optional[float] = None,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
        pnl: Optional[float] = None,
        candle_ts: Any = "",
        snapshot: Optional[Dict[str, Any]] = None,
        note: str = "",
    ) -> None:
        _s = (side or "").strip().upper()
        if event == "SESSION_SUMMARY":
            if _s not in ("BUY", "SELL"):
                _s = self.last_side or "SELL"
        else:
            if _s in ("BUY", "SELL"):
                self.last_side = _s
            else:
                _s = self.last_side or "BUY"
        side = _s
        snap = snapshot or {}
        row = {
            "logged_at": datetime.now().isoformat(timespec="seconds"),
            "mode": self.mode,
            "event": event,
            "symbol": symbol,
            "side": side,
            "qty": "" if qty is None else qty,
            "entry_price": "" if entry_price is None else round(float(entry_price), 2),
            "exit_price": "" if exit_price is None else round(float(exit_price), 2),
            "sl": "" if sl is None else round(float(sl), 2),
            "tp": "" if tp is None else round(float(tp), 2),
            "pnl": "" if pnl is None else round(float(pnl), 4),
            "candle_ts": "" if candle_ts is None else str(candle_ts),
            "capital": snap.get("capital", ""),
            "realized_pnl": snap.get("realized_pnl", ""),
            "completed_trades": snap.get("completed_trade_count", ""),
            "note": note,
        }
        with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.FIELDNAMES)
            writer.writerow(row)
