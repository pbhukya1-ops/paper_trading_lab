from datetime import datetime
from zoneinfo import ZoneInfo

from brokers.groww_feed import closed_candles_only
from options_helper import get_option_ltp


def test_forming_candle_is_dropped():
    candles = [{"timestamp": datetime(2026, 12, 31, 10, 0)}, {"timestamp": datetime(2026, 12, 31, 10, 5)}]
    assert closed_candles_only(candles, "5m", now=datetime(2026, 12, 31, 10, 7)) == candles[:1]


def test_option_ltp_accepts_symbol_string():
    class Api:
        def get_ltp(self, exchange_trading_symbols, segment):
            return {exchange_trading_symbols: 101.5}

    assert get_option_ltp(Api(), "NIFTY26JAN25000CE") == 101.5


def test_2027_holidays_are_closed_and_new_year_is_open():
    from market_holidays import is_market_open_day

    ist = ZoneInfo("Asia/Kolkata")
    assert not is_market_open_day(datetime(2027, 3, 10, 10, 0, tzinfo=ist))[0]
    assert not is_market_open_day(datetime(2027, 10, 29, 10, 0, tzinfo=ist))[0]
    assert is_market_open_day(datetime(2027, 1, 1, 10, 0, tzinfo=ist))[0]
