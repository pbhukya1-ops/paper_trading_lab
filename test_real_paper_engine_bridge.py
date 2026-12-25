import inspect
import sys
from datetime import datetime, timedelta

sys.path.insert(0, "/data/data/com.termux/files/home/paper_trading_lab")

from app.paper_engine import PaperEngine
from app.position import Position
from app.strategy.targets import TargetGeometry
from brokers.groww_feed import GrowwMarketFeed

print("TargetGeometry sig:", inspect.signature(TargetGeometry))


def build_target_geometry(price: float, stop_offset: float, target_offset: float) -> TargetGeometry:
    sig = inspect.signature(TargetGeometry)
    kwargs = {}
    stop_price = price - stop_offset
    target_price = price + target_offset
    rr = target_offset / stop_offset if stop_offset else 2.0

    for name, param in sig.parameters.items():
        if name == "self":
            continue
        if name in ("direction", "side"):
            kwargs[name] = "LONG_GEOMETRY"
        elif name in ("entry_price", "entry"):
            kwargs[name] = price
        elif name in ("stop_price", "stop_loss", "stop"):
            kwargs[name] = stop_price
        elif name in ("target_price", "take_profit", "target"):
            kwargs[name] = target_price
        elif name in ("reference_price", "ref_price"):
            kwargs[name] = price
        elif name in ("risk_distance", "risk"):
            kwargs[name] = stop_offset
        elif name in ("reward_distance", "reward"):
            kwargs[name] = target_offset
        elif name in ("reward_risk_ratio", "rr", "risk_reward"):
            kwargs[name] = rr
        elif param.default is not inspect.Parameter.empty:
            continue
        else:
            kwargs[name] = None
    return TargetGeometry(**kwargs)


class RealPaperEngineBridge:
    def __init__(self, engine: PaperEngine, entry_level: float = 100.0, stop_offset: float = 5.0, target_offset: float = 10.0) -> None:
        self.engine = engine
        self.entry_level = entry_level
        self.stop_offset = stop_offset
        self.target_offset = target_offset

    def handle_candle(self, candle: dict) -> None:
        close_price = float(candle["close"])
        ts = candle["timestamp"]

        if self.engine.current_position is None and close_price > self.entry_level:
            if not self.engine.can_open_position():
                print(f"[{ts}] CANNOT OPEN POSITION at {close_price}")
                return

            stop_price = close_price - self.stop_offset
            qty = self.engine.calculate_position_size(
                entry_price=close_price,
                stop_price=stop_price,
                direction="LONG_GEOMETRY",
            )
            geom = build_target_geometry(close_price, self.stop_offset, self.target_offset)
            pos = Position(direction="LONG_GEOMETRY", quantity=qty, target_geometry=geom)
            opened = self.engine.open_position(pos, entry_time=ts)
            print(f"[{ts}] OPENED pos={opened}")

        elif self.engine.current_position is not None:
            if close_price >= self.entry_level + 8.0 or close_price <= self.entry_level - self.stop_offset:
                trade = self.engine.close_position(exit_price=close_price, exit_time=ts)
                print(f"[{ts}] CLOSED trade={trade}")


class SimulatedGrowwFeed(GrowwMarketFeed):
    def subscribe_candles(self, symbols, interval, on_candle):
        if not self._connected:
            raise RuntimeError("GrowwMarketFeed is not connected. Call connect() first.")
        base_time = datetime(2026, 12, 15, 9, 20, 0)
        sample_closes = [99.0, 101.0, 104.5, 109.0]
        for idx, close_val in enumerate(sample_closes):
            on_candle({
                "symbol": symbols[0],
                "interval": interval,
                "open": close_val - 0.5,
                "high": close_val + 0.5,
                "low": close_val - 1.0,
                "close": close_val,
                "timestamp": base_time + timedelta(minutes=5 * idx),
            })


if __name__ == "__main__":
    engine = PaperEngine()
    bridge = RealPaperEngineBridge(engine=engine, entry_level=100.0, stop_offset=5.0, target_offset=10.0)
    feed = SimulatedGrowwFeed(api_key="TEST_KEY", access_token="TEST_TOKEN")
    feed.connect()
    feed.subscribe_candles(symbols=["NIFTY 50"], interval="5m", on_candle=bridge.handle_candle)
    feed.disconnect()
    print("FINAL account_snapshot:", engine.account_snapshot)
    print("TRADE history count:", len(engine.trade_history))
