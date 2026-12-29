from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional


class Direction(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    NO_ACTION = "NO_ACTION"


@dataclass(frozen=True)
class BarEvent:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    symbol: str = "NIFTY"


@dataclass(frozen=True)
class SignalEvent:
    timestamp: datetime
    symbol: str
    direction: Direction
    qty: int = 1
    entry_hint: Optional[float] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    rejection_reasons: List[str] = field(default_factory=list)
    meta: Dict[str, object] = field(default_factory=dict)


@dataclass
class OpenPosition:
    symbol: str
    direction: Direction
    qty: int
    entry_time: datetime
    entry_price: float
    stop_loss: Optional[float]
    target: Optional[float]
    entry_fees: float
    entry_slippage: float


@dataclass(frozen=True)
class TradeRecord:
    symbol: str
    direction: Direction
    qty: int
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    gross_pnl: float
    total_fees: float
    total_slippage: float
    net_pnl: float
    exit_reason: str  # "STOP_LOSS", "TARGET", "EOD_SQUARE_OFF", "REVERSE_SIGNAL"
    r_multiple: Optional[float] = None


@dataclass
class BacktestResult:
    trades: List[TradeRecord]
    equity_curve: List[float]
    gate_rejections: Dict[str, int]
    metrics: Dict[str, float]
