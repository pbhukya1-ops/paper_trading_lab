from datetime import datetime
from app.paper_engine import PaperEngine
from app.position import Position
from app.strategy.targets import TargetGeometry


def build_long_target_geometry(
    entry_price: float,
    stop_offset: float,
    target_offset: float,
) -> TargetGeometry:
    stop_price = entry_price - stop_offset
    target_price = entry_price + target_offset
    reward_risk_ratio = target_offset / stop_offset if stop_offset > 0 else 2.0
    return TargetGeometry(
        direction="LONG_GEOMETRY",
        reference_price=entry_price,
        entry_price=entry_price,
        stop_price=stop_price,
        target_price=target_price,
        risk_distance=stop_offset,
        reward_distance=target_offset,
        reward_risk_ratio=reward_risk_ratio,
    )


class RealPaperEngineBridge:
    """మార్కెట్ క్యాండిల్స్‌ను PaperEngine తో అనుసంధానించే కామన్ బ్రిడ్జ్."""

    def __init__(
        self,
        engine: PaperEngine,
        entry_level: float,
        stop_offset: float = 5.0,
        target_offset: float = 10.0,
    ) -> None:
        self.engine = engine
        self.entry_level = entry_level
        self.stop_offset = stop_offset
        self.target_offset = target_offset

    def handle_candle(self, candle: dict) -> None:
        close_price = float(candle["close"])
        ts: datetime = candle["timestamp"]

        if self.engine.current_position is None and close_price > self.entry_level:
            if not self.engine.can_open_position():
                return

            stop_price = close_price - self.stop_offset
            qty = self.engine.calculate_position_size(
                entry_price=close_price,
                stop_price=stop_price,
                direction="LONG_GEOMETRY",
            )
            geometry = build_long_target_geometry(
                entry_price=close_price,
                stop_offset=self.stop_offset,
                target_offset=self.target_offset,
            )
            position = Position(
                direction="LONG_GEOMETRY",
                quantity=qty,
                target_geometry=geometry,
            )
            self.engine.open_position(position, entry_time=ts)
            print(f"[{ts}] OPENED qty={qty} entry={close_price} sl={geometry.stop_price} tp={geometry.target_price}")

        elif self.engine.current_position is not None:
            geom = self.engine.current_position.target_geometry
            if close_price >= geom.target_price or close_price <= geom.stop_price:
                trade = self.engine.close_position(exit_price=close_price, exit_time=ts)
                print(f"[{ts}] CLOSED exit={close_price} pnl={trade.realized_pnl}")
