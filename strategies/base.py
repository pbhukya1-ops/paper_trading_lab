from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class StrategySignal:
    action: str  # "BUY", "SELL", "HOLD", "EXIT"
    strategy: str
    reason: str
    sl_points: float = 30.0
    tp_points: float = 60.0
    meta: Dict[str, Any] = field(default_factory=dict)


class BaseStrategy:
    name: str = "base"
    style: str = "intraday"  # scalping | intraday | swing | positional | options | quant
    default_sl: float = 30.0
    default_tp: float = 60.0

    def evaluate(
        self,
        candles: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None,
    ) -> StrategySignal:
        raise NotImplementedError
