from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CostConfig:
    slippage_points: float = 1.0          # per unit, applied adversely
    brokerage_per_order: float = 20.0     # flat INR per leg
    stt_sell_pct: float = 0.000625        # example intraday/options sell STT (adjust for instrument)
    exchange_txn_pct: float = 0.0005      # exchange turnover fee
    sebi_pct: float = 0.000001            # SEBI turnover fee
    stamp_duty_buy_pct: float = 0.00003   # buy-side stamp duty
    gst_pct: float = 0.18                 # GST on (brokerage + exchange + SEBI)


class CostModel:
    def __init__(self, config: CostConfig | None = None) -> None:
        self.config = config or CostConfig()

    def apply_slippage(self, price: float, side: str) -> float:
        """Apply adverse slippage. side: 'BUY' or 'SELL'."""
        if side == "BUY":
            return price + self.config.slippage_points
        return max(0.05, price - self.config.slippage_points)

    def estimate_fees(self, fill_price: float, qty: int, side: str) -> float:
        """Estimate statutory + brokerage fees for a single leg."""
        turnover = fill_price * qty
        brokerage = self.config.brokerage_per_order
        exchange_fee = turnover * self.config.exchange_txn_pct
        sebi_fee = turnover * self.config.sebi_pct
        gst = (brokerage + exchange_fee + sebi_fee) * self.config.gst_pct

        stt = turnover * self.config.stt_sell_pct if side == "SELL" else 0.0
        stamp = turnover * self.config.stamp_duty_buy_pct if side == "BUY" else 0.0

        return round(brokerage + exchange_fee + sebi_fee + gst + stt + stamp, 2)
