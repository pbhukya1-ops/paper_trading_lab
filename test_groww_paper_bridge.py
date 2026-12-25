import sys
from datetime import datetime, timedelta

sys.path.insert(0, "/data/data/com.termux/files/home/paper_trading_lab")

from brokers.groww_feed import GrowwMarketFeed


class DummyPaperBridge:
    """లైవ్/సిమ్యులేటెడ్ క్యాండిల్స్‌ను PaperEngine లాజిక్‌తో కలిపే బ్రిడ్జ్."""

    def __init__(self, entry_level: float = 100.0, qty: float = 200.0) -> None:
        self.entry_level = entry_level
        self.qty = qty
        self.position_open = False
        self.entry_price = None
        self.realized_pnl = 0.0

    def handle_candle(self, candle: dict) -> None:
        close_price = float(candle["close"])
        ts = candle["timestamp"]

        # Simple breakout entry & target/stop exit test
        if not self.position_open and close_price > self.entry_level:
            self.position_open = True
            self.entry_price = close_price
            print(f"[{ts}] OPEN LONG  qty={self.qty} at price={self.entry_price}")
        elif self.position_open and close_price >= self.entry_price + 8.0:
            pnl = (close_price - self.entry_price) * self.qty
            self.realized_pnl += pnl
            self.position_open = False
            print(f"[{ts}] CLOSE LONG at price={close_price} | pnl={pnl} | total_pnl={self.realized_pnl}")
            self.entry_price = None


class SimulatedGrowwFeed(GrowwMarketFeed):
    """growwapi లేకుండానే క్యాండిల్స్‌ను సిమ్యులేట్ చేసే సబ్‌క్లాస్."""

    def subscribe_candles(self, symbols, interval, on_candle):
        if not self._connected:
            raise RuntimeError("GrowwMarketFeed is not connected. Call connect() first.")

        base_time = datetime(2026, 12, 15, 9, 20, 0)
        sample_closes = [99.0, 101.0, 104.5, 109.0]

        for idx, close_val in enumerate(sample_closes):
            candle = {
                "symbol": symbols[0],
                "interval": interval,
                "open": close_val - 0.5,
                "high": close_val + 0.5,
                "low": close_val - 1.0,
                "close": close_val,
                "timestamp": base_time + timedelta(minutes=5 * idx),
            }
            on_candle(candle)


if __name__ == "__main__":
    bridge = DummyPaperBridge(entry_level=100.0, qty=200.0)
    feed = SimulatedGrowwFeed(api_key="TEST_KEY", access_token="TEST_TOKEN")

    feed.connect()
    feed.subscribe_candles(symbols=["NIFTY 50"], interval="5m", on_candle=bridge.handle_candle)
    feed.disconnect()

    print(f"FINAL_REALIZED_PNL={bridge.realized_pnl}")
