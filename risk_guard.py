from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


class RiskGuard:
    def __init__(
        self,
        max_daily_loss: float = 3000.0,
        square_off_hour: int = 15,
        square_off_minute: int = 20,
        brokerage_per_order: float = 20.0,
    ):
        self.max_daily_loss = abs(float(max_daily_loss))
        self.square_off_hour = square_off_hour
        self.square_off_minute = square_off_minute
        self.brokerage_per_order = float(brokerage_per_order)
        self.realized_pnl = 0.0
        self.killed = False

    def is_square_off_time(self, dt: datetime | None = None) -> bool:
        now = dt.astimezone(IST) if dt else datetime.now(IST)
        return (now.hour, now.minute) >= (self.square_off_hour, self.square_off_minute)

    def estimate_charges(self, buy_value: float, sell_value: float, orders: int = 2) -> float:
        """Estimate F&O options charges: brokerage + STT + exchange + GST + stamp duty."""
        brokerage = self.brokerage_per_order * orders
        turnover = buy_value + sell_value
        stt = sell_value * 0.001  # ~0.1% on option sell premium
        exchange_txn = turnover * 0.00035
        sebi_stamp = buy_value * 0.00003 + turnover * 0.000001
        gst = (brokerage + exchange_txn) * 0.18
        return round(brokerage + stt + exchange_txn + sebi_stamp + gst, 2)

    def record_trade_pnl(self, gross_pnl: float, buy_value: float = 0.0, sell_value: float = 0.0) -> float:
        charges = self.estimate_charges(buy_value, sell_value) if (buy_value or sell_value) else 0.0
        net_pnl = round(float(gross_pnl) - charges, 2)
        self.realized_pnl = round(self.realized_pnl + net_pnl, 2)
        if self.realized_pnl <= -self.max_daily_loss:
            self.killed = True
        return net_pnl

    def can_trade(self, dt: datetime | None = None) -> tuple[bool, str]:
        if self.killed:
            return False, f"KILL SWITCH HIT (Net PnL: {self.realized_pnl} <= -{self.max_daily_loss})"
        if self.is_square_off_time(dt):
            return False, f"AUTO SQUARE-OFF TIME ({self.square_off_hour:02d}:{self.square_off_minute:02d} IST)"
        return True, "OK"


if __name__ == "__main__":
    rg = RiskGuard(max_daily_loss=3000.0)
    print("Can trade now:", rg.can_trade())
    net1 = rg.record_trade_pnl(gross_pnl=-1500.0, buy_value=10000, sell_value=8500)
    print(f"After Trade 1 | net={net1} | total={rg.realized_pnl} | status={rg.can_trade()}")
    net2 = rg.record_trade_pnl(gross_pnl=-1600.0, buy_value=10000, sell_value=8400)
    print(f"After Trade 2 | net={net2} | total={rg.realized_pnl} | status={rg.can_trade()}")

import json
import math
import os

MACRO_STATE_PATH = "logs/macro_state.json"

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
