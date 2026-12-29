from __future__ import annotations

from collections import Counter
from datetime import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .broker_sim import BrokerSimulator
from .cost_model import CostModel
from .models import BacktestResult, BarEvent, Direction, SignalEvent

DecisionFn = Callable[[Sequence[BarEvent]], SignalEvent]


class BacktestEngine:
    def __init__(
        self,
        decision_fn: DecisionFn,
        initial_cash: float = 100_000.0,
        cost_model: CostModel | None = None,
        entry_cutoff: Optional[time] = None,
        square_off_time: Optional[time] = None,
        max_daily_loss: Optional[float] = None,
        max_trades_per_day: Optional[int] = None,
        max_consec_losses: Optional[int] = None,
        sl_cooldown_bars: int = 0,
    ) -> None:
        self.decision_fn = decision_fn
        self.broker = BrokerSimulator(initial_cash=initial_cash, cost_model=cost_model)
        self.entry_cutoff = entry_cutoff
        self.square_off_time = square_off_time
        self.max_daily_loss = max_daily_loss
        self.max_trades_per_day = max_trades_per_day
        self.max_consec_losses = max_consec_losses
        self.sl_cooldown_bars = max(0, int(sl_cooldown_bars))
        self.gate_rejections: Counter[str] = Counter()
        self.equity_curve: List[float] = []

    def _sync_closed_trades(
        self,
        seen_trades: int,
        consec_losses: int,
        cooldown_left: int,
    ) -> Tuple[int, int, int]:
        trades = self.broker.trades
        while seen_trades < len(trades):
            t = trades[seen_trades]
            seen_trades += 1
            if t.net_pnl <= 0:
                consec_losses += 1
                if t.exit_reason == "STOP_LOSS" and self.sl_cooldown_bars > 0:
                    cooldown_left = self.sl_cooldown_bars
            else:
                consec_losses = 0
        return seen_trades, consec_losses, cooldown_left

    def run(self, bars: Sequence[BarEvent]) -> BacktestResult:
        if not bars:
            return BacktestResult([], [], {}, self._compute_metrics())

        current_day = bars[0].timestamp.date()
        day_start_cash = self.broker.cash
        day_trades = 0
        consec_losses = 0
        cooldown_left = 0
        seen_trades = 0
        prev_bar: Optional[BarEvent] = None

        for i, bar in enumerate(bars):
            bar_day = bar.timestamp.date()
            if prev_bar is not None and bar_day != current_day:
                self.broker.pending_signal = None
                if self.square_off_time is not None and self.broker.position is not None:
                    self.broker.force_close(prev_bar, reason="EOD_SQUARE_OFF")
                    if self.equity_curve:
                        self.equity_curve[-1] = round(self.broker.cash, 2)
                # Do not carry yesterday's EOD close/losses into today
                seen_trades = len(self.broker.trades)
                current_day = bar_day
                day_start_cash = self.broker.cash
                day_trades = 0
                consec_losses = 0
                cooldown_left = 0

            bar_time = bar.timestamp.time()
            if self.square_off_time is not None and bar_time >= self.square_off_time:
                self.broker.pending_signal = None
                if self.broker.position is not None:
                    self.broker.on_bar_intrabar(bar)
                    if self.broker.position is not None:
                        self.broker.force_close(bar, reason="EOD_SQUARE_OFF")
                seen_trades = len(self.broker.trades)
                self.gate_rejections["SESSION:after_square_off"] += 1
                self.equity_curve.append(round(self.broker.cash, 2))
                prev_bar = bar
                continue

            if cooldown_left > 0:
                cooldown_left -= 1

            had_pos = self.broker.position is not None
            self.broker.on_bar_open(bar)
            if (not had_pos) and (self.broker.position is not None):
                day_trades += 1

            self.broker.on_bar_intrabar(bar)
            seen_trades, consec_losses, cooldown_left = self._sync_closed_trades(
                seen_trades, consec_losses, cooldown_left
            )

            signal = self.decision_fn(bars[: i + 1])

            if signal.meta.get("exit_signal"):
                self.broker.pending_signal = None
                if self.broker.position is not None:
                    self.broker.force_close(bar, reason="STRATEGY_EXIT")
                    seen_trades, consec_losses, cooldown_left = self._sync_closed_trades(
                        seen_trades, consec_losses, cooldown_left
                    )
                for reason in signal.rejection_reasons:
                    self.gate_rejections[reason] += 1
            elif signal.direction == Direction.NO_ACTION:
                for reason in signal.rejection_reasons:
                    self.gate_rejections[reason] += 1
            elif self.broker.position is not None:
                self.gate_rejections["POSITION:already_open"] += 1
            else:
                daily_pnl = self.broker.cash - day_start_cash
                if self.entry_cutoff is not None and bar_time >= self.entry_cutoff:
                    self.gate_rejections["SESSION:after_entry_cutoff"] += 1
                elif self.max_trades_per_day is not None and day_trades >= self.max_trades_per_day:
                    self.gate_rejections["RISK:max_trades_per_day"] += 1
                elif self.max_daily_loss is not None and daily_pnl <= -abs(self.max_daily_loss):
                    self.gate_rejections["RISK:daily_loss_limit"] += 1
                elif self.max_consec_losses is not None and consec_losses >= self.max_consec_losses:
                    self.gate_rejections["RISK:max_consec_losses"] += 1
                elif cooldown_left > 0:
                    self.gate_rejections["RISK:sl_cooldown"] += 1
                else:
                    self.broker.queue_signal(signal)

            self.equity_curve.append(round(self.broker.cash, 2))
            prev_bar = bar

        self.broker.force_close(bars[-1], reason="END_OF_DATA")
        if self.equity_curve:
            self.equity_curve[-1] = round(self.broker.cash, 2)

        return BacktestResult(
            trades=self.broker.trades,
            equity_curve=self.equity_curve,
            gate_rejections=dict(self.gate_rejections.most_common()),
            metrics=self._compute_metrics(),
        )

    def _compute_metrics(self) -> Dict[str, float]:
        trades = self.broker.trades
        total = len(trades)
        if total == 0:
            return {
                "total_trades": 0.0,
                "win_rate_pct": 0.0,
                "net_pnl": 0.0,
                "profit_factor": 0.0,
                "max_drawdown": 0.0,
                "avg_r": 0.0,
            }

        wins = [t.net_pnl for t in trades if t.net_pnl > 0]
        losses = [t.net_pnl for t in trades if t.net_pnl <= 0]
        gross_win = sum(wins)
        gross_loss = abs(sum(losses))

        peak = self.broker.initial_cash
        max_dd = 0.0
        for eq in self.equity_curve:
            peak = max(peak, eq)
            max_dd = max(max_dd, peak - eq)

        r_vals = [t.r_multiple for t in trades if t.r_multiple is not None]

        return {
            "total_trades": float(total),
            "win_rate_pct": round((len(wins) / total) * 100, 2),
            "net_pnl": round(sum(t.net_pnl for t in trades), 2),
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else float("inf"),
            "max_drawdown": round(max_dd, 2),
            "avg_r": round(sum(r_vals) / len(r_vals), 2) if r_vals else 0.0,
        }
