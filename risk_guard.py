from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import math
import os
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
MACRO_STATE_PATH = "logs/macro_state.json"


def _to_ist(dt: datetime | None = None) -> datetime:
    if dt is None:
        return datetime.now(IST)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


class RiskGuard:
    def __init__(
        self,
        max_daily_loss: float = 3000.0,
        square_off_hour: int = 15,
        square_off_minute: int = 15,
        brokerage_per_order: float = 20.0,
        max_trades_per_day: int = 3,
        max_consec_losses: int = 2,
        sl_cooldown_minutes: int = 15,
        entry_cutoff_hour: int = 14,
        entry_cutoff_minute: int = 45,
    ):
        self.max_daily_loss = abs(float(max_daily_loss))
        self.square_off_hour = square_off_hour
        self.square_off_minute = square_off_minute
        self.brokerage_per_order = float(brokerage_per_order)
        self.max_trades_per_day = int(max_trades_per_day)
        self.max_consec_losses = int(max_consec_losses)
        self.sl_cooldown_minutes = max(0, int(sl_cooldown_minutes))
        self.entry_cutoff_hour = entry_cutoff_hour
        self.entry_cutoff_minute = entry_cutoff_minute

        self.current_day: date | None = None
        self.realized_pnl = 0.0
        self.killed = False
        self.trades_today = 0
        self.consec_losses = 0
        self.cooldown_until: datetime | None = None

    def _ensure_day(self, now: datetime) -> None:
        day = now.date()
        if self.current_day != day:
            self.current_day = day
            self.realized_pnl = 0.0
            self.killed = False
            self.trades_today = 0
            self.consec_losses = 0
            self.cooldown_until = None

    def is_square_off_time(self, dt: datetime | None = None) -> bool:
        now = _to_ist(dt)
        return (now.hour, now.minute) >= (self.square_off_hour, self.square_off_minute)

    def is_entry_cutoff_time(self, dt: datetime | None = None) -> bool:
        now = _to_ist(dt)
        return (now.hour, now.minute) >= (self.entry_cutoff_hour, self.entry_cutoff_minute)

    def estimate_charges(self, buy_value: float, sell_value: float, orders: int = 2) -> float:
        """Estimate F&O options charges: brokerage + STT + exchange + GST + stamp duty."""
        brokerage = self.brokerage_per_order * orders
        turnover = buy_value + sell_value
        stt = sell_value * 0.0015  # 0.15% on option sell premium (from 1 Apr 2026)
        exchange_txn = turnover * 0.0003553  # 0.03553% NSE options (Nov 2026)
        sebi_stamp = buy_value * 0.00003 + turnover * 0.000001
        gst = (brokerage + exchange_txn) * 0.18
        return round(brokerage + stt + exchange_txn + sebi_stamp + gst, 2)

    def record_trade_entry(self, dt: datetime | None = None) -> None:
        now = _to_ist(dt)
        self._ensure_day(now)
        self.trades_today += 1

    def record_trade_pnl(
        self,
        gross_pnl: float,
        buy_value: float = 0.0,
        sell_value: float = 0.0,
        dt: datetime | None = None,
        exit_reason: str = "",
    ) -> float:
        now = _to_ist(dt)
        self._ensure_day(now)
        charges = self.estimate_charges(buy_value, sell_value) if (buy_value or sell_value) else 0.0
        net_pnl = round(float(gross_pnl) - charges, 2)
        self.realized_pnl = round(self.realized_pnl + net_pnl, 2)

        if net_pnl > 0:
            self.consec_losses = 0
        else:
            self.consec_losses += 1
            reason_up = exit_reason.strip().upper()
            if self.sl_cooldown_minutes > 0 and (reason_up == "STOP_LOSS" or (not reason_up and net_pnl < 0)):
                self.cooldown_until = now + timedelta(minutes=self.sl_cooldown_minutes)

        if self.realized_pnl <= -self.max_daily_loss:
            self.killed = True
        return net_pnl

    def can_trade(self, dt: datetime | None = None, check_entry_cutoff: bool = True) -> tuple[bool, str]:
        now = _to_ist(dt)
        self._ensure_day(now)
        if self.killed:
            return False, f"KILL SWITCH HIT (Net PnL: {self.realized_pnl} <= -{self.max_daily_loss})"
        if self.is_square_off_time(now):
            return False, f"AUTO SQUARE-OFF TIME ({self.square_off_hour:02d}:{self.square_off_minute:02d} IST)"
        if check_entry_cutoff and self.is_entry_cutoff_time(now):
            return False, f"ENTRY CUTOFF ({self.entry_cutoff_hour:02d}:{self.entry_cutoff_minute:02d} IST)"
        if self.max_trades_per_day > 0 and self.trades_today >= self.max_trades_per_day:
            return False, f"MAX TRADES/DAY HIT ({self.trades_today}/{self.max_trades_per_day})"
        if self.max_consec_losses > 0 and self.consec_losses >= self.max_consec_losses:
            return False, f"MAX CONSEC LOSSES HIT ({self.consec_losses}/{self.max_consec_losses})"
        if self.cooldown_until is not None and now < self.cooldown_until:
            return False, f"SL COOLDOWN UNTIL {self.cooldown_until.strftime('%H:%M')} IST"
        return True, "OK"


def get_macro_state() -> dict:
    """logs/macro_state.json nundi macro risk state ni load chestundi."""
    default = {"regime": "NORMAL", "size_multiplier": 1.0, "risk_score": 0, "flags": []}
    if not os.path.exists(MACRO_STATE_PATH):
        return default
    try:
        with open(MACRO_STATE_PATH, "r") as f:
            data = json.load(f)
        return {
            "regime": data.get("regime", "NORMAL"),
            "size_multiplier": float(data.get("size_multiplier", 1.0)),
            "risk_score": int(data.get("risk_score", 0)),
            "flags": data.get("flags", []),
        }
    except Exception:
        return default


def apply_macro_sizing(base_lots: int, min_lots: int = 1) -> tuple[int, dict]:
    """Base lots ki macro size_multiplier apply chestundi."""
    macro = get_macro_state()
    mult = macro["size_multiplier"]
    adjusted = math.floor(base_lots * mult)
    final_lots = max(min_lots, adjusted) if base_lots > 0 else 0
    return final_lots, macro


if __name__ == "__main__":
    rg = RiskGuard(max_daily_loss=3000.0)
    t0 = datetime(2026, 12, 29, 10, 0, tzinfo=IST)
    print("Can trade 10:00:", rg.can_trade(t0))
    rg.record_trade_entry(t0)
    net1 = rg.record_trade_pnl(-1500.0, 10000, 8500, dt=t0, exit_reason="STOP_LOSS")
    print(f"After Trade 1 | net={net1} | 10:05={rg.can_trade(t0 + timedelta(minutes=5))}")
    print(f"After cooldown | 10:15={rg.can_trade(t0 + timedelta(minutes=15))}")
    rg.record_trade_entry(t0 + timedelta(minutes=15))
    net2 = rg.record_trade_pnl(-1600.0, 10000, 8400, dt=t0 + timedelta(minutes=20), exit_reason="STOP_LOSS")
    print(f"After Trade 2 | net={net2} | total={rg.realized_pnl} | status={rg.can_trade(t0 + timedelta(minutes=40))}")
