from __future__ import annotations

from typing import List, Optional

from .cost_model import CostModel
from .models import BarEvent, Direction, OpenPosition, SignalEvent, TradeRecord


class BrokerSimulator:
    def __init__(self, initial_cash: float, cost_model: CostModel | None = None) -> None:
        self.initial_cash = initial_cash
        self.cash = initial_cash
        self.cost_model = cost_model or CostModel()
        self.position: Optional[OpenPosition] = None
        self.pending_signal: Optional[SignalEvent] = None
        self.trades: List[TradeRecord] = []

    def queue_signal(self, signal: SignalEvent) -> None:
        """Signal generated on bar t close; executed on bar t+1 open."""
        if signal.direction in (Direction.LONG, Direction.SHORT):
            self.pending_signal = signal

    def on_bar_open(self, bar: BarEvent) -> None:
        """Fill any pending signal from the previous bar close."""
        if self.pending_signal is None:
            return

        sig = self.pending_signal
        self.pending_signal = None

        if self.position is not None:
            return

        side = "BUY" if sig.direction == Direction.LONG else "SELL"
        fill_price = self.cost_model.apply_slippage(bar.open, side)
        fees = self.cost_model.estimate_fees(fill_price, sig.qty, side)
        slippage = abs(fill_price - bar.open) * sig.qty

        self.position = OpenPosition(
            symbol=sig.symbol,
            direction=sig.direction,
            qty=sig.qty,
            entry_time=bar.timestamp,
            entry_price=fill_price,
            stop_loss=sig.stop_loss,
            target=sig.target,
            entry_fees=fees,
            entry_slippage=slippage,
        )

    def on_bar_intrabar(self, bar: BarEvent) -> None:
        """Conservative check: if both SL and Target touch in the same bar, SL wins."""
        if self.position is None:
            return

        pos = self.position
        exit_price: Optional[float] = None
        exit_reason: Optional[str] = None

        if pos.direction == Direction.LONG:
            if pos.stop_loss is not None and bar.low <= pos.stop_loss:
                exit_price, exit_reason = min(pos.stop_loss, bar.open), "STOP_LOSS"
            elif pos.target is not None and bar.high >= pos.target:
                exit_price, exit_reason = pos.target, "TARGET"
        else:
            if pos.stop_loss is not None and bar.high >= pos.stop_loss:
                exit_price, exit_reason = max(pos.stop_loss, bar.open), "STOP_LOSS"
            elif pos.target is not None and bar.low <= pos.target:
                exit_price, exit_reason = pos.target, "TARGET"

        if exit_price is not None and exit_reason is not None:
            self._close_position(bar, exit_price, exit_reason)

    def force_close(self, bar: BarEvent, reason: str = "EOD_SQUARE_OFF") -> None:
        if self.position is not None:
            self._close_position(bar, bar.close, reason)

    def _close_position(self, bar: BarEvent, raw_exit_price: float, reason: str) -> None:
        assert self.position is not None
        pos = self.position

        exit_side = "SELL" if pos.direction == Direction.LONG else "BUY"
        fill_price = self.cost_model.apply_slippage(raw_exit_price, exit_side)
        exit_fees = self.cost_model.estimate_fees(fill_price, pos.qty, exit_side)
        exit_slippage = abs(fill_price - raw_exit_price) * pos.qty

        if pos.direction == Direction.LONG:
            gross_pnl = (fill_price - pos.entry_price) * pos.qty
            risk = (pos.entry_price - pos.stop_loss) * pos.qty if pos.stop_loss else None
        else:
            gross_pnl = (pos.entry_price - fill_price) * pos.qty
            risk = (pos.stop_loss - pos.entry_price) * pos.qty if pos.stop_loss else None

        total_fees = round(pos.entry_fees + exit_fees, 2)
        total_slippage = round(pos.entry_slippage + exit_slippage, 2)
        net_pnl = round(gross_pnl - total_fees, 2)
        r_mult = round(net_pnl / risk, 2) if risk and risk > 0 else None

        self.cash += net_pnl
        self.trades.append(
            TradeRecord(
                symbol=pos.symbol,
                direction=pos.direction,
                qty=pos.qty,
                entry_time=pos.entry_time,
                exit_time=bar.timestamp,
                entry_price=pos.entry_price,
                exit_price=fill_price,
                gross_pnl=round(gross_pnl, 2),
                total_fees=total_fees,
                total_slippage=total_slippage,
                net_pnl=net_pnl,
                exit_reason=reason,
                r_multiple=r_mult,
            )
        )
        self.position = None
