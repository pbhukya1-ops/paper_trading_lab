from typing import Any, Dict, List, Optional
from .base import BaseStrategy, StrategySignal


def _closes(candles: List[Dict[str, Any]]) -> List[float]:
    return [float(c["close"]) for c in candles]


def _ema(values: List[float], period: int) -> float:
    if not values:
        return 0.0
    k = 2.0 / (period + 1)
    ema = values[0]
    for v in values[1:]:
        ema = v * k + ema * (1.0 - k)
    return ema


def _rsi(values: List[float], period: int = 14) -> float:
    if len(values) < period + 1:
        return 50.0
    gains, losses = 0.0, 0.0
    for i in range(-period, 0):
        diff = values[i] - values[i - 1]
        if diff >= 0:
            gains += diff
        else:
            losses -= diff
    if losses == 0:
        return 100.0
    rs = gains / losses
    return 100.0 - (100.0 / (1.0 + rs))


# 1. Scalping (Fast momentum / VWAP-proxy bounce)
class ScalpingStrategy(BaseStrategy):
    name = "scalping"
    style = "scalping"
    sl_points = 10.0
    tp_points = 15.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        if len(candles) < 6:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)
        c = _closes(candles[-10:])
        avg = sum(c[:-1]) / len(c[:-1])
        last = candles[-1]
        prev = candles[-2]
        if float(last["close"]) > float(prev["high"]) and float(last["close"]) > avg:
            return StrategySignal("BUY", self.name, "scalp_micro_breakout_up", self.sl_points, self.tp_points)
        if float(last["close"]) < float(prev["low"]) and float(last["close"]) < avg:
            return StrategySignal("SELL", self.name, "scalp_micro_breakout_down", self.sl_points, self.tp_points)
        return StrategySignal("HOLD", self.name, "no_scalp_edge", self.sl_points, self.tp_points)


# 2. Trend Following (9/21 EMA Crossover - Intraday / Swing / Positional)
class TrendFollowingStrategy(BaseStrategy):
    name = "trend_following"
    style = "intraday"
    sl_points = 30.0
    tp_points = 60.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        if len(candles) < 25:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)

        # Dynamic volatility / regime detection from last 10 candles
        ranges = []
        for row in candles[-10:]:
            try:
                h = float(row.get("high", row.get("h", 0)))
                l = float(row.get("low", row.get("l", 0)))
                if h >= l and h > 0:
                    ranges.append(h - l)
            except Exception:
                pass
        avg_rng = (sum(ranges) / len(ranges)) if ranges else 15.0

        if avg_rng >= 18.0:
            fast_p, slow_p, regime = 5, 13, "trending"
            sl = round(max(15.0, min(35.0, avg_rng * 1.1)), 1)
            tp = round(max(25.0, min(60.0, avg_rng * 1.8)), 1)
        else:
            fast_p, slow_p, regime = 9, 21, "choppy"
            sl = round(max(12.0, min(25.0, avg_rng * 1.0)), 1)
            tp = round(max(18.0, min(40.0, avg_rng * 1.5)), 1)

        c = _closes(candles)
        fast_now, slow_now = _ema(c, fast_p), _ema(c, slow_p)
        fast_prev, slow_prev = _ema(c[:-1], fast_p), _ema(c[:-1], slow_p)
        tag = f"ema_{fast_p}_{slow_p}_{regime}"

        if fast_prev <= slow_prev and fast_now > slow_now:
            return StrategySignal("BUY", self.name, f"{tag}_bull_cross", sl, tp)
        if fast_prev >= slow_prev and fast_now < slow_now:
            return StrategySignal("SELL", self.name, f"{tag}_bear_cross", sl, tp)
        return StrategySignal("HOLD", self.name, f"{tag}_no_crossover", sl, tp)


# 3. Mean Reversion (Bollinger + RSI)
class MeanReversionStrategy(BaseStrategy):
    name = "mean_reversion"
    style = "intraday"
    sl_points = 20.0
    tp_points = 30.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        if len(candles) < 21:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)
        c = _closes(candles[-20:])
        mean = sum(c) / len(c)
        var = sum((x - mean) ** 2 for x in c) / len(c)
        std = var ** 0.5
        upper, lower = mean + 2 * std, mean - 2 * std
        last = c[-1]
        rsi = _rsi(_closes(candles), 14)
        if last <= lower and rsi < 30:
            return StrategySignal("BUY", self.name, f"bb_lower_rsi_{rsi:.1f}", self.sl_points, self.tp_points)
        if last >= upper and rsi > 70:
            return StrategySignal("SELL", self.name, f"bb_upper_rsi_{rsi:.1f}", self.sl_points, self.tp_points)
        return StrategySignal("HOLD", self.name, "within_bands", self.sl_points, self.tp_points)


# 4. Breakout / ORB (Opening Range or N-candle High/Low)
class BreakoutORBStrategy(BaseStrategy):
    name = "breakout_orb"
    style = "intraday"
    sl_points = 30.0
    tp_points = 60.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        if len(candles) < 6:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)
        last_day = str(candles[-1].get("timestamp") or "")[:10]
        if last_day:
            day_candles = [x for x in candles if str(x.get("timestamp") or "")[:10] == last_day]
            if len(day_candles) < 4:
                return StrategySignal("HOLD", self.name, "orb_forming", self.sl_points, self.tp_points)
            orb_window = day_candles[:3]
        else:
            orb_window = candles[:3]
        orb_high = max(float(x["high"]) for x in orb_window)
        orb_low = min(float(x["low"]) for x in orb_window)
        last_close = float(candles[-1]["close"])
        prev_close = float(candles[-2]["close"])
        if prev_close <= orb_high < last_close:
            return StrategySignal("BUY", self.name, "orb_high_breakout", self.sl_points, self.tp_points)
        if prev_close >= orb_low > last_close:
            return StrategySignal("SELL", self.name, "orb_low_breakdown", self.sl_points, self.tp_points)
        return StrategySignal("HOLD", self.name, "inside_orb", self.sl_points, self.tp_points)


# 5. Swing Trading (20/50 EMA Pullback)
class SwingPullbackStrategy(BaseStrategy):
    name = "swing_pullback"
    style = "swing"
    sl_points = 60.0
    tp_points = 150.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        if len(candles) < 55:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)
        c = _closes(candles)
        ema20, ema50 = _ema(c, 20), _ema(c, 50)
        last = candles[-1]
        if ema20 > ema50 and float(last["low"]) <= ema20 <= float(last["close"]):
            return StrategySignal("BUY", self.name, "swing_ema20_pullback_up", self.sl_points, self.tp_points)
        if ema20 < ema50 and float(last["high"]) >= ema20 >= float(last["close"]):
            return StrategySignal("SELL", self.name, "swing_ema20_pullback_down", self.sl_points, self.tp_points)
        return StrategySignal("HOLD", self.name, "no_swing_pullback", self.sl_points, self.tp_points)


# 6. Positional Trading (Macro Trend: Close vs 50/100 EMA)
class PositionalTrendStrategy(BaseStrategy):
    name = "positional_trend"
    style = "positional"
    sl_points = 120.0
    tp_points = 360.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        if len(candles) < 105:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)
        c = _closes(candles)
        ema50, ema100 = _ema(c, 50), _ema(c, 100)
        if c[-1] > ema50 > ema100:
            return StrategySignal("BUY", self.name, "macro_uptrend", self.sl_points, self.tp_points)
        if c[-1] < ema50 < ema100:
            return StrategySignal("SELL", self.name, "macro_downtrend", self.sl_points, self.tp_points)
        return StrategySignal("HOLD", self.name, "macro_neutral", self.sl_points, self.tp_points)


# 7. Price Action & SMC (BOS + FVG proxy)
class SMCPriceActionStrategy(BaseStrategy):
    name = "smc_price_action"
    style = "intraday"
    sl_points = 25.0
    tp_points = 75.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        if len(candles) < 5:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)
        c1, c2, c3 = candles[-3], candles[-2], candles[-1]
        # Bullish Fair Value Gap + break of previous high
        if float(c3["low"]) > float(c1["high"]) and float(c3["close"]) > float(c2["high"]):
            return StrategySignal("BUY", self.name, "smc_bull_fvg_bos", self.sl_points, self.tp_points)
        # Bearish Fair Value Gap + break of previous low
        if float(c3["high"]) < float(c1["low"]) and float(c3["close"]) < float(c2["low"]):
            return StrategySignal("SELL", self.name, "smc_bear_fvg_bos", self.sl_points, self.tp_points)
        return StrategySignal("HOLD", self.name, "no_fvg_bos", self.sl_points, self.tp_points)


# 8. Options Non-Directional (Iron Condor / Strangle range check)
class OptionsRangeStrategy(BaseStrategy):
    name = "options_range"
    style = "options"
    sl_points = 25.0
    tp_points = 25.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        ctx = context or {}
        iv_rank = float(ctx.get("iv_rank", 50.0))
        if len(candles) < 20:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)
        window = candles[-20:]
        high = max(float(x["high"]) for x in window)
        low = min(float(x["low"]) for x in window)
        mid = (high + low) / 2.0
        range_pct = ((high - low) / mid) * 100.0 if mid else 0.0
        if range_pct <= 0.8 and iv_rank >= 35.0:
            return StrategySignal(
                "SELL",
                self.name,
                f"range_bound_iron_condor_iv_{iv_rank:.0f}",
                self.sl_points,
                self.tp_points,
                meta={"structure": "iron_condor", "range_pct": round(range_pct, 2)},
            )
        return StrategySignal("HOLD", self.name, "range_too_wide_or_low_iv", self.sl_points, self.tp_points)


# 9. Quant / Pairs / Arbitrage (Z-score spread mean reversion)
class PairsArbitrageStrategy(BaseStrategy):
    name = "pairs_arbitrage"
    style = "quant"
    sl_points = 20.0
    tp_points = 40.0

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        ctx = context or {}
        zscore = ctx.get("spread_zscore")
        if zscore is None:
            return StrategySignal("HOLD", self.name, "missing_spread_zscore", self.sl_points, self.tp_points)
        z = float(zscore)
        if z <= -2.0:
            return StrategySignal("BUY", self.name, f"pair_spread_long_z_{z:.2f}", self.sl_points, self.tp_points)
        if z >= 2.0:
            return StrategySignal("SELL", self.name, f"pair_spread_short_z_{z:.2f}", self.sl_points, self.tp_points)
        if abs(z) < 0.3:
            return StrategySignal("EXIT", self.name, f"pair_spread_reverted_z_{z:.2f}", self.sl_points, self.tp_points)
        return StrategySignal("HOLD", self.name, f"pair_neutral_z_{z:.2f}", self.sl_points, self.tp_points)


def _mtf_15m_confirm(candles: List[Dict[str, Any]], action: str) -> tuple[bool, str]:
    """Confirm 5m BUY/SELL signal against previous 9 five-minute candles (~15m zone)."""
    if action not in ("BUY", "SELL") or len(candles) < 10:
        return True, "mtf_skip"
    lookback = candles[-10:-1]  # previous 9 five-min candles (45 mins)
    highs, lows = [], []
    for row in lookback:
        try:
            h = float(row.get("high", row.get("h", 0)))
            l = float(row.get("low", row.get("l", 0)))
            if h > 0 and l > 0:
                highs.append(h)
                lows.append(l)
        except Exception:
            pass
    if not highs or not lows:
        return True, "mtf_nodata"
    try:
        curr_close = float(candles[-1].get("close", candles[-1].get("c", 0)))
    except Exception:
        return True, "mtf_noclose"

    # Use last 3 five-min candles (15m block) as primary breakout level
    prev_15m_high = max(highs[-3:]) if len(highs) >= 3 else max(highs)
    prev_15m_low = min(lows[-3:]) if len(lows) >= 3 else min(lows)

    if action == "BUY":
        if curr_close >= prev_15m_high:
            return True, f"mtf15m_ok_h{prev_15m_high:.1f}"
        return False, f"mtf15m_blocked_buy_h{prev_15m_high:.1f}"
    if action == "SELL":
        if curr_close <= prev_15m_low:
            return True, f"mtf15m_ok_l{prev_15m_low:.1f}"
        return False, f"mtf15m_blocked_sell_l{prev_15m_low:.1f}"
    return True, "mtf_ok"


class AutoAdaptiveStrategy(BaseStrategy):
    """Rule-based adaptive meta-strategy switching by time & volatility regime."""
    name = "auto_adaptive"
    style = "intraday"
    sl_points = 25.0
    tp_points = 45.0

    def __init__(self) -> None:
        self._trend = TrendFollowingStrategy()
        self._mean_rev = MeanReversionStrategy()
        self._orb = BreakoutORBStrategy()

    def evaluate(self, candles: List[Dict[str, Any]], context: Optional[Dict[str, Any]] = None) -> StrategySignal:
        if len(candles) < 25:
            return StrategySignal("HOLD", self.name, "insufficient_candles", self.sl_points, self.tp_points)

        # Check IST time window from last candle timestamp if available
        last_ts = str(candles[-1].get("ts") or candles[-1].get("timestamp") or candles[-1].get("time") or "")
        is_morning_orb = any(
            hhmm in last_ts
            for hhmm in ("09:30", "09:35", "09:40", "09:45", "09:50", "09:55", "10:00", "10:05", "10:10", "10:15")
        )

        # Compute recent 10-candle average range
        ranges = []
        for row in candles[-10:]:
            try:
                h = float(row.get("high", row.get("h", 0)))
                l = float(row.get("low", row.get("l", 0)))
                if h >= l and h > 0:
                    ranges.append(h - l)
            except Exception:
                pass
        avg_rng = (sum(ranges) / len(ranges)) if ranges else 15.0

        # Regime 1: Morning Opening ORB (09:30 - 10:15)
        if is_morning_orb:
            sig = self._orb.evaluate(candles, context)
            if sig.action in ("BUY", "SELL"):
                ok, mtf_tag = _mtf_15m_confirm(candles, sig.action)
                if not ok:
                    return StrategySignal("HOLD", self.name, f"orb_{mtf_tag}", sig.sl_points, sig.tp_points)
                return StrategySignal(sig.action, self.name, f"orb_{sig.reason}_{mtf_tag}", sig.sl_points, sig.tp_points)

        # Regime 2: High Momentum / Trending -> TrendFollowing (EMA 5/13)
        if avg_rng >= 18.0:
            sig = self._trend.evaluate(candles, context)
            ok, mtf_tag = _mtf_15m_confirm(candles, sig.action)
            if not ok:
                return StrategySignal("HOLD", self.name, f"trend_{mtf_tag}", sig.sl_points, sig.tp_points)
            return StrategySignal(sig.action, self.name, f"trend_{sig.reason}_{mtf_tag}", sig.sl_points, sig.tp_points)

        # Regime 3: Sideways / Choppy -> MeanReversion (Bollinger + RSI) first, fallback to EMA 9/21
        mr_sig = self._mean_rev.evaluate(candles, context)
        if mr_sig.action in ("BUY", "SELL"):
            ok, mtf_tag = _mtf_15m_confirm(candles, mr_sig.action)
            if ok:
                return StrategySignal(mr_sig.action, self.name, f"mr_{mr_sig.reason}_{mtf_tag}", mr_sig.sl_points, mr_sig.tp_points)

        tf_sig = self._trend.evaluate(candles, context)
        ok, mtf_tag = _mtf_15m_confirm(candles, tf_sig.action)
        if not ok:
            return StrategySignal("HOLD", self.name, f"choppy_{mtf_tag}", tf_sig.sl_points, tf_sig.tp_points)
        return StrategySignal(tf_sig.action, self.name, f"choppy_{tf_sig.reason}_{mtf_tag}", tf_sig.sl_points, tf_sig.tp_points)
