import os
import inspect
import math
from datetime import time
from typing import Any, Dict, Optional
from app.paper_engine import PaperEngine
from app.position import Position
from app.strategy.targets import TargetGeometry
from brokers.trade_logger import TradeLogger


def calc_lot_qty(
    capital: float,
    price: float,
    lot_size: int = 1,
    capital_fraction: float = 0.5,
    min_lots: int = 1,
) -> int:
    if price <= 0 or capital <= 0 or lot_size <= 0:
        return 0
    budget = capital * capital_fraction
    raw_qty = budget / price
    lots = math.floor(raw_qty / lot_size)
    if lots < min_lots:
        return 0
    return lots * lot_size


def _build_target_geometry(
    entry_price: float,
    stop_price: float,
    target_price: float,
    stop_offset: float,
    target_offset: float,
    geometry_direction: str = "LONG_GEOMETRY",
) -> TargetGeometry:
    sig = inspect.signature(TargetGeometry.__init__)
    params = sig.parameters
    kwargs: Dict[str, Any] = {}
    rr = target_offset / stop_offset if stop_offset > 0 else 2.0

    mapping = {
        "direction": geometry_direction,
        "reference_price": entry_price,
        "entry_price": entry_price,
        "stop_price": stop_price,
        "target_price": target_price,
        "risk_distance": stop_offset,
        "reward_distance": target_offset,
        "reward_risk_ratio": rr,
    }
    for k, v in mapping.items():
        if k in params:
            kwargs[k] = v
    return TargetGeometry(**kwargs)


def _calc_ema(values, period: int):
    if not values or period <= 0:
        return None
    k = 2.0 / (period + 1.0)
    ema = float(values[0])
    for v in values[1:]:
        ema = float(v) * k + ema * (1.0 - k)
    return ema

def _extract_day_key(ts: Any) -> str:
    s = str(ts)
    return s[:10] if len(s) >= 10 else s


def _parse_hhmm(hhmm: str, fallback: time) -> time:
    try:
        parts = hhmm.strip().split(":")
        h = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 0
        s = int(parts[2]) if len(parts) > 2 else 0
        return time(hour=h, minute=m, second=s)
    except Exception:
        return fallback


def _extract_candle_time(ts: Any) -> Optional[time]:
    if hasattr(ts, "time") and callable(ts.time):
        return ts.time()
    s = str(ts).strip()
    if " " in s:
        t_part = s.split(" ", 1)[1].strip()
    elif "T" in s:
        t_part = s.split("T", 1)[1].strip()
    else:
        return None
    t_part = t_part.split("+", 1)[0].split("-", 1)[0].strip()
    return _parse_hhmm(t_part, time(0, 0, 0))


class TunedPaperBridge:
    """
    Previous candle breakout + lot/integer quantity + SL/TP
    + daily risk rules + entry time filter + TradeLogger
    """

    def __init__(
        self,
        engine: PaperEngine,
        lot_size: int = 1,
        capital_fraction: float = 0.5,
        stop_offset: float = 25.0,
        target_offset: float = 50.0,
        min_lots: int = 1,
        logger: Optional[TradeLogger] = None,
        max_trades_per_day: int = 0,
        max_daily_loss: float = 0.0,
        entry_start: str = "09:15",
        entry_end: str = "14:30",
    ) -> None:
        self.engine = engine
        self.lot_size = max(1, int(lot_size))
        self.capital_fraction = float(capital_fraction)
        self.stop_offset = float(stop_offset)
        self.target_offset = float(target_offset)
        self.min_lots = max(1, int(min_lots))
        self.logger = logger
        self.max_trades_per_day = max(0, int(max_trades_per_day))
        self.max_daily_loss = max(0.0, float(max_daily_loss))
        self.entry_start_str = entry_start
        self.entry_end_str = entry_end
        self.entry_start_time = _parse_hhmm(entry_start, time(9, 15, 0))
        self.entry_end_time = _parse_hhmm(entry_end, time(14, 30, 0))

        self.prev_candle: Optional[Dict[str, Any]] = None
        self.recent_candles: list[Dict[str, Any]] = []
        self.mom_enabled: bool = os.getenv("MOMENTUM_FILTER", "1").strip() in ("1", "true", "yes", "on")
        self.min_candle_range: float = float(os.getenv("MIN_CANDLE_RANGE", "10.0"))
        self.min_body_move: float = float(os.getenv("MIN_BODY_MOVE", "5.0"))
        self.mom_lookback: int = max(1, int(os.getenv("MOM_LOOKBACK", "3")))
        self.min_net_move: float = float(os.getenv("MIN_NET_MOVE", "15.0"))
        self.ema_fast_period: int = max(2, int(os.getenv("EMA_FAST_PERIOD", "5")))
        self.ema_slow_period: int = max(3, int(os.getenv("EMA_SLOW_PERIOD", "13")))
        self.min_ema_gap: float = float(os.getenv("MIN_EMA_GAP", "4.0"))
        self.min_ema_slope: float = float(os.getenv("MIN_EMA_SLOPE", "0.5"))
        self.active_sl: Optional[float] = None
        self.active_tp: Optional[float] = None
        self.active_entry: Optional[float] = None
        self.active_qty: Optional[int] = None
        self.active_symbol: str = "NSE-NIFTY"

        self.current_day: Optional[str] = None
        self.day_trade_count: int = 0
        self.day_pnl: float = 0.0
        self.consec_losses = 0
        self.cooldown_until = None
        self.day_halted: bool = False

    def _roll_day_if_needed(self, ts: Any) -> None:
        day_key = _extract_day_key(ts)
        if self.current_day != day_key:
            self.current_day = day_key
            self.day_trade_count = 0
            self.day_pnl = 0.0
            self.consec_losses = 0
            self.cooldown_until = None
            self.day_halted = False

    def _record_day_pnl(self, pnl: Any) -> None:
        if pnl is None:
            return
        try:
            val = float(pnl)
        except (TypeError, ValueError):
            return
        self.day_pnl += val
        _max_csl = int(getattr(self, "max_consec_losses", 0) or 0)
        _cd_min = int(getattr(self, "sl_cooldown_minutes", 0) or 0)
        if val > 0.0:
            self.consec_losses = 0
        else:
            self.consec_losses = int(getattr(self, "consec_losses", 0) or 0) + 1
            if _cd_min > 0:
                from datetime import datetime as _dt_cls, timedelta as _td_cls
                try:
                    _raw_ts = getattr(self, "_last_ts", None)
                    _dt = _raw_ts if isinstance(_raw_ts, _dt_cls) else _dt_cls.fromisoformat(str(_raw_ts).strip())
                    self.cooldown_until = _dt + _td_cls(minutes=_cd_min)
                except Exception:
                    pass
            if _max_csl > 0 and self.consec_losses >= _max_csl:
                self.day_halted = True
        if self.max_daily_loss > 0.0 and self.day_pnl <= -self.max_daily_loss:
            self.day_halted = True

    def _is_within_entry_window(self, ts: Any) -> bool:
        c_time = _extract_candle_time(ts)
        if c_time is None:
            return True
        return self.entry_start_time <= c_time <= self.entry_end_time

    def _can_open_new_trade(self, ts: Any) -> bool:
        if self.day_halted:
            return False
        if self.max_trades_per_day > 0 and self.day_trade_count >= self.max_trades_per_day:
            return False
        _max_csl = int(getattr(self, "max_consec_losses", 0) or 0)
        if _max_csl > 0 and int(getattr(self, "consec_losses", 0) or 0) >= _max_csl:
            return False
        _cd_until = getattr(self, "cooldown_until", None)
        if _cd_until is not None:
            from datetime import datetime as _dt_cls
            try:
                _now = ts if isinstance(ts, _dt_cls) else _dt_cls.fromisoformat(str(ts).strip())
                if (_now.tzinfo is not None) != (_cd_until.tzinfo is not None):
                    _now = _now.replace(tzinfo=None)
                    _cd_until = _cd_until.replace(tzinfo=None)
                if _now < _cd_until:
                    return False
            except Exception:
                pass
        if not self._is_within_entry_window(ts):
            return False
        return True

    def _get_capital(self) -> float:
        snap = getattr(self.engine, "account_snapshot", {}) or {}
        return float(snap.get("capital", snap.get("starting_capital", 100000.0)))

    def _clear_active_trade(self) -> None:
        self.active_sl = None
        self.active_tp = None
        self.active_entry = None
        self.active_qty = None

    def _build_position(
        self,
        symbol: str,
        side: str,
        qty: int,
        entry_price: float,
        entry_time: Any,
        sl: float,
        tp: float,
        stop_offset: Optional[float] = None,
        target_offset: Optional[float] = None,
    ) -> Position:
        sig = inspect.signature(Position.__init__)
        params = sig.parameters
        kwargs: Dict[str, Any] = {}
        geometry_direction = "LONG_GEOMETRY" if side.upper() in ("BUY", "LONG") else "SHORT_GEOMETRY"

        for name in ("symbol", "ticker"):
            if name in params:
                kwargs[name] = symbol
                break

        if "side" in params:
            kwargs["side"] = side

        if "direction" in params:
            kwargs["direction"] = geometry_direction

        for name in ("qty", "quantity"):
            if name in params:
                kwargs[name] = qty
                break

        for name in ("entry_price", "price"):
            if name in params:
                kwargs[name] = entry_price
                break

        for name in ("entry_time", "timestamp", "opened_at"):
            if name in params:
                kwargs[name] = entry_time
                break

        for name in ("stop_loss", "sl", "stop_price"):
            if name in params:
                kwargs[name] = sl
                break

        for name in ("take_profit", "tp", "target_price"):
            if name in params:
                kwargs[name] = tp
                break

        if "target_geometry" in params:
            kwargs["target_geometry"] = _build_target_geometry(
                entry_price=entry_price,
                stop_price=sl,
                target_price=tp,
                stop_offset=self.stop_offset if stop_offset is None else stop_offset,
                target_offset=self.target_offset if target_offset is None else target_offset,
                geometry_direction=geometry_direction,
            )

        return Position(**kwargs)

    def _open_engine_position(
        self,
        position_obj: Position,
        entry_price: float,
        entry_time: Any,
    ) -> Any:
        sig = inspect.signature(self.engine.open_position)
        params = sig.parameters
        kwargs: Dict[str, Any] = {}

        if "position" in params:
            kwargs["position"] = position_obj

        if "entry_time" in params:
            kwargs["entry_time"] = entry_time
        elif "timestamp" in params:
            kwargs["timestamp"] = entry_time

        if "entry_price" in params:
            kwargs["entry_price"] = entry_price
        elif "price" in params:
            kwargs["price"] = entry_price

        return self.engine.open_position(**kwargs)

    def _record_candle_history(self, candle: Dict[str, Any]) -> None:
        self.recent_candles.append(candle)
        if len(self.recent_candles) > 200:
            self.recent_candles = self.recent_candles[-200:]

    def _is_sideways_regime(self) -> bool:
        if len(self.recent_candles) < 30:
            return False
        try:
            from datetime import datetime, timezone
            from app.data.candle import Candle
            from app.strategy.analyzer import analyze_timeframe
            from app.strategy.regime import classify_market_regime

            objs = []
            for c in self.recent_candles[-60:]:
                ts = c.get("timestamp")
                if isinstance(ts, str):
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                elif isinstance(ts, datetime):
                    dt = ts
                else:
                    dt = datetime.now(timezone.utc)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                o = float(c.get("open", c.get("close", 0.0)))
                h = float(c.get("high", o))
                l = float(c.get("low", o))
                cl = float(c.get("close", o))
                v = float(c.get("volume", 0.0))
                objs.append(Candle(timestamp=dt, open=o, high=h, low=l, close=cl, volume=v))
            res = analyze_timeframe("5m", objs)
            reg = classify_market_regime(res.high_classifications, res.low_classifications)
            return reg.market_regime == "RANGE"
        except Exception:
            return False

    def _has_momentum(self, candle: Dict[str, Any]) -> bool:
        if not self.mom_enabled:
            return True

        c_open = float(candle.get("open", candle.get("close", 0.0)))
        c_high = float(candle.get("high", c_open))
        c_low = float(candle.get("low", c_open))
        c_close = float(candle.get("close", c_open))

        # 1) range & body momentum check
        candle_range = c_high - c_low
        body_move = abs(c_close - c_open)
        if candle_range < self.min_candle_range or body_move < self.min_body_move:
            return False

        # 2) N candles net move check
        hist = self.recent_candles
        if len(hist) > self.mom_lookback:
            prev_close = float(hist[-(self.mom_lookback + 1)].get("close", c_close))
            net_move = abs(c_close - prev_close)
            if net_move < self.min_net_move:
                return False

        # 3) EMA separation check
        closes = [float(c.get("close", 0.0)) for c in hist[-max(self.ema_slow_period + 5, 25):]]
        if len(closes) >= self.ema_slow_period:
            ema_fast_now = _calc_ema(closes, self.ema_fast_period)
            ema_slow_now = _calc_ema(closes, self.ema_slow_period)
            if ema_fast_now is not None and ema_slow_now is not None:
                if abs(ema_fast_now - ema_slow_now) < self.min_ema_gap:
                    return False
                if len(closes) > 1:
                    ema_fast_prev = _calc_ema(closes[:-1], self.ema_fast_period)
                    if ema_fast_prev is not None and abs(ema_fast_now - ema_fast_prev) < self.min_ema_slope:
                        return False

        return True

    def handle_candle(
        self,
        candle: Dict[str, Any],
        signal_side: Optional[str] = None,
        sl_offset: Optional[float] = None,
        tp_offset: Optional[float] = None,
    ) -> None:
        _side = (signal_side or "BUY").strip().upper()
        if _side not in ("BUY", "SELL"):
            _side = "BUY"
        ts = candle["timestamp"]
        self._last_ts = ts
        self._roll_day_if_needed(ts)
        symbol = candle.get("symbol", "NSE-NIFTY")
        high = float(candle["high"])
        low = float(candle["low"])

        pos = getattr(self.engine, "current_position", None)
        if pos is not None and self.active_sl is not None and self.active_tp is not None:
            _pos_side = getattr(self, "active_side", "BUY")
            _sl_hit = (high >= self.active_sl) if _pos_side == "SELL" else (low <= self.active_sl)
            if _sl_hit:
                # gap past the stop fills at the open, not at the stop price
                _open = float(candle.get("open", self.active_sl))
                _fill = max(self.active_sl, _open) if _pos_side == "SELL" else min(self.active_sl, _open)
                closed = self.engine.close_position(exit_price=_fill, exit_time=ts)
                pnl = getattr(closed, "realized_pnl", None)
                self._record_day_pnl(pnl)
                print(f"[{ts}] SL_HIT exit={_fill:.2f} pnl={pnl}")
                if self.logger is not None:
                    self.logger.log_event(
                        event="SL_HIT",
                        symbol=self.active_symbol,
                        side=_pos_side,
                        qty=self.active_qty,
                        entry_price=self.active_entry,
                        exit_price=_fill,
                        sl=self.active_sl,
                        tp=self.active_tp,
                        pnl=pnl,
                        candle_ts=ts,
                        snapshot=getattr(self.engine, "account_snapshot", {}),
                    )
                self._clear_active_trade()
                self.prev_candle = candle
                return

            _pos_side = getattr(self, "active_side", "BUY")
            _tp_hit = (low <= self.active_tp) if _pos_side == "SELL" else (high >= self.active_tp)
            if _tp_hit:
                closed = self.engine.close_position(exit_price=self.active_tp, exit_time=ts)
                pnl = getattr(closed, "realized_pnl", None)
                self._record_day_pnl(pnl)
                print(f"[{ts}] TP_HIT exit={self.active_tp:.2f} pnl={pnl}")
                if self.logger is not None:
                    self.logger.log_event(
                        event="TP_HIT",
                        symbol=self.active_symbol,
                        side=_pos_side,
                        qty=self.active_qty,
                        entry_price=self.active_entry,
                        exit_price=self.active_tp,
                        sl=self.active_sl,
                        tp=self.active_tp,
                        pnl=pnl,
                        candle_ts=ts,
                        snapshot=getattr(self.engine, "account_snapshot", {}),
                    )
                self._clear_active_trade()
                self.prev_candle = candle
                return

        pos_after = getattr(self.engine, "current_position", None)
        self._record_candle_history(candle)
        if pos_after is None and isinstance(signal_side, str) and signal_side.strip().upper() in ("BUY", "SELL") and self.prev_candle is not None and self._can_open_new_trade(ts):
            if not self._has_momentum(candle):
                _side = signal_side.upper() if signal_side and signal_side.upper() in ("BUY", "SELL") else "BUY"
                print(f"[{ts}] SKIP({_side}): low_momentum range={high-low:.2f}")
                self.prev_candle = candle
                return
            if self._is_sideways_regime():
                print(f"[{ts}] SKIP({_side}): sideways_regime")
                self.prev_candle = candle
                return
            if _side == "SELL":
                trigger_level = float(self.prev_candle["low"])
                _triggered = low <= trigger_level
                # signal is known only after this candle closes -> fill at close
                entry_price = float(candle["close"])
            else:
                trigger_level = float(self.prev_candle["high"])
                _triggered = high >= trigger_level
                entry_price = float(candle["close"])
            if _triggered:
                qty = calc_lot_qty(
                    capital=self._get_capital(),
                    price=entry_price,
                    lot_size=self.lot_size,
                    capital_fraction=self.capital_fraction,
                    min_lots=self.min_lots,
                )
                if qty > 0:
                    _sl_off = self.stop_offset
                    if sl_offset is not None:
                        try:
                            _sv = float(sl_offset)
                            if _sv > 0:
                                _sl_off = _sv
                        except (TypeError, ValueError):
                            pass
                    _tp_off = self.target_offset
                    if tp_offset is not None:
                        try:
                            _tv = float(tp_offset)
                            if _tv > 0:
                                _tp_off = _tv
                        except (TypeError, ValueError):
                            pass
                    if _side == "SELL":
                        sl = round(entry_price + _sl_off, 2)
                        tp = round(entry_price - _tp_off, 2)
                    else:
                        sl = round(entry_price - _sl_off, 2)
                        tp = round(entry_price + _tp_off, 2)
                    position_obj = self._build_position(
                        symbol=symbol,
                        side=(signal_side.upper() if signal_side and signal_side.upper() in ("BUY", "SELL") else "BUY"),
                        qty=qty,
                        entry_price=entry_price,
                        entry_time=ts,
                        sl=sl,
                        tp=tp,
                        stop_offset=_sl_off,
                        target_offset=_tp_off,
                    )
                    self._open_engine_position(
                        position_obj=position_obj,
                        entry_price=entry_price,
                        entry_time=ts,
                    )
                    self.day_trade_count += 1
                    self.active_sl = sl
                    self.active_tp = tp
                    self.active_entry = entry_price
                    self.active_qty = qty
                    self.active_symbol = symbol
                    self.active_side = _side
                    self.last_side = _side
                    print(f"[{ts}] OPENED qty={qty} entry={entry_price:.2f} sl={sl:.2f} tp={tp:.2f}")
                    if self.logger is not None:
                        self.logger.log_event(
                            event="OPENED",
                            symbol=symbol,
                            side=(signal_side.upper() if signal_side and signal_side.upper() in ("BUY", "SELL") else "BUY"),
                            qty=qty,
                            entry_price=entry_price,
                            sl=sl,
                            tp=tp,
                            candle_ts=ts,
                            snapshot=getattr(self.engine, "account_snapshot", {}),
                        )

        self.prev_candle = candle
