from abc import ABC, abstractmethod
from datetime import datetime
from typing import Callable, Optional


class BaseBrokerFeed(ABC):
    """మార్కెట్ డేటా (ticks / candles) కోసం కామన్ ఇంటర్‌ఫేస్."""

    @abstractmethod
    def connect(self) -> None:
        """API సెషన్ / స్ట్రీమ్ కనెక్ట్ చేయండి."""

    @abstractmethod
    def disconnect(self) -> None:
        """కనెక్షన్ క్లోజ్ చేయండి."""

    @abstractmethod
    def subscribe_candles(
        self,
        symbols: list[str],
        interval: str,
        on_candle: Callable[[dict], None],
    ) -> None:
        """క్యాండిల్ అప్‌డేట్స్ (ఉదా: '5m') వచ్చినప్పుడు on_candle కాల్‌బ్యాక్‌ను పిలవండి."""


class BaseOrderExecutor(ABC):
    """ఆర్డర్ ఎగ్జిక్యూషన్ కోసం కామన్ ఇంటర్‌ఫేస్ (ప్రస్తుతం Paper mode లోనే ఉంచండి)."""

    @abstractmethod
    def place_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "MARKET",
        price: Optional[float] = None,
        timestamp: Optional[datetime] = None,
    ) -> dict:
        """ఆర్డర్ ప్లేస్ చేసి రెస్పాన్స్ డిక్షనరీ రిటర్న్ చేయండి."""
