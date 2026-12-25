import os
from typing import Dict, Type
from .base import BaseStrategy
from .builtin import (
    BreakoutORBStrategy,
    MeanReversionStrategy,
    OptionsRangeStrategy,
    PairsArbitrageStrategy,
    PositionalTrendStrategy,
    ScalpingStrategy,
    SMCPriceActionStrategy,
    SwingPullbackStrategy,
    AutoAdaptiveStrategy,
    TrendFollowingStrategy,
)

STRATEGY_REGISTRY: Dict[str, Type[BaseStrategy]] = {
    "scalping": ScalpingStrategy,
    "auto_adaptive": AutoAdaptiveStrategy,
    "trend_following": TrendFollowingStrategy,
    "mean_reversion": MeanReversionStrategy,
    "breakout_orb": BreakoutORBStrategy,
    "swing_pullback": SwingPullbackStrategy,
    "positional_trend": PositionalTrendStrategy,
    "smc_price_action": SMCPriceActionStrategy,
    "options_range": OptionsRangeStrategy,
    "pairs_arbitrage": PairsArbitrageStrategy,
}


def get_strategy(name: str | None = None) -> BaseStrategy:
    key = (name or os.getenv("ACTIVE_STRATEGY", "trend_following")).strip().lower()
    if key not in STRATEGY_REGISTRY:
        valid = ", ".join(sorted(STRATEGY_REGISTRY.keys()))
        raise ValueError(f"Unknown strategy '{key}'. Available: {valid}")
    return STRATEGY_REGISTRY[key]()
