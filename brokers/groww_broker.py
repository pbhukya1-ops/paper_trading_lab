from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyotp
from growwapi import GrowwAPI


class ReadOnlyBrokerError(RuntimeError):
    """Raised if any order/mutation method is ever invoked on the read-only adapter."""


def load_dotenv_if_missing(env_path: Path | None = None) -> None:
    path = env_path or (Path(__file__).resolve().parent.parent / ".env")
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


@dataclass
class GrowwReadOnlyBroker:
    totp_token: str
    totp_secret: str
    token_ttl_seconds: int = 900
    _client: GrowwAPI | None = None
    _token_issued_at: float = 0.0

    @classmethod
    def from_env(cls, env_path: Path | None = None) -> "GrowwReadOnlyBroker":
        load_dotenv_if_missing(env_path)
        token = os.environ.get("GROWW_TOTP_TOKEN", "").strip()
        secret = os.environ.get("GROWW_TOTP_SECRET", "").strip()
        if not token or not secret:
            raise ValueError("Missing GROWW_TOTP_TOKEN or GROWW_TOTP_SECRET in environment/.env")
        return cls(totp_token=token, totp_secret=secret)

    def _ensure_client(self, force_refresh: bool = False) -> GrowwAPI:
        now = time.monotonic()
        if (
            self._client is None
            or force_refresh
            or (now - self._token_issued_at) >= self.token_ttl_seconds
        ):
            totp_code = pyotp.TOTP(self.totp_secret).now()
            access_token = GrowwAPI.get_access_token(
                api_key=self.totp_token,
                totp=totp_code,
            )
            self._client = GrowwAPI(access_token)
            self._token_issued_at = now
        return self._client

    def get_margin(self) -> dict[str, Any]:
        client = self._ensure_client()
        data = client.get_available_margin_details()
        return data if isinstance(data, dict) else {"raw": data}

    def get_quote(
        self,
        trading_symbol: str,
        exchange: str | None = None,
        segment: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        ex = exchange or client.EXCHANGE_NSE
        seg = segment or client.SEGMENT_CASH
        data = client.get_quote(
            exchange=ex,
            segment=seg,
            trading_symbol=trading_symbol,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_holdings(self, timeout: int = 5) -> Any:
        client = self._ensure_client()
        if hasattr(client, "get_holdings_for_user"):
            return client.get_holdings_for_user(timeout=timeout)
        raise AttributeError("GrowwAPI client does not expose get_holdings_for_user")

    def get_instrument(
        self,
        groww_symbol: str | None = None,
        trading_symbol: str | None = None,
        exchange_token: str | None = None,
        exchange: str | None = None,
    ) -> Any:
        client = self._ensure_client()
        if groww_symbol:
            return client.get_instrument_by_groww_symbol(groww_symbol=groww_symbol)
        if exchange_token:
            return client.get_instrument_by_exchange_token(exchange_token=str(exchange_token))
        if trading_symbol:
            ex = exchange or client.EXCHANGE_NSE
            return client.get_instrument_by_exchange_and_trading_symbol(
                exchange=ex,
                trading_symbol=trading_symbol,
            )
        raise ValueError("Provide groww_symbol, trading_symbol, or exchange_token")

    def get_ltp(self, exchange_trading_symbols: str, segment: str | None = None) -> Any:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        return client.get_ltp(
            exchange_trading_symbols=exchange_trading_symbols,
            segment=seg,
        )

    def get_order_list(
        self,
        segment: str | None = None,
        page: int = 0,
        page_size: int = 100,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        kwargs: dict[str, Any] = {"page": page, "page_size": page_size}
        if segment:
            kwargs["segment"] = segment
        data = client.get_order_list(**kwargs)
        return data if isinstance(data, dict) else {"raw": data}

    def get_order_detail(self, groww_order_id: str, segment: str | None = None) -> dict[str, Any]:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        data = client.get_order_detail(groww_order_id=groww_order_id, segment=seg)
        return data if isinstance(data, dict) else {"raw": data}

    def get_order_status(self, groww_order_id: str, segment: str | None = None) -> dict[str, Any]:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        data = client.get_order_status(groww_order_id=groww_order_id, segment=seg)
        return data if isinstance(data, dict) else {"raw": data}

    def get_order_status_by_reference(
        self,
        order_reference_id: str,
        segment: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        data = client.get_order_status_by_reference(
            order_reference_id=order_reference_id,
            segment=seg,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_trade_list_for_order(
        self,
        groww_order_id: str,
        segment: str | None = None,
        page: int = 0,
        page_size: int = 50,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        data = client.get_trade_list_for_order(
            groww_order_id=groww_order_id,
            segment=seg,
            page=page,
            page_size=page_size,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def modify_order(self, *args: Any, **kwargs: Any) -> None:
        raise ReadOnlyBrokerError("GrowwReadOnlyBroker is strictly read-only; modify_order is disabled.")

    def cancel_order(self, *args: Any, **kwargs: Any) -> None:
        raise ReadOnlyBrokerError("GrowwReadOnlyBroker is strictly read-only; cancel_order is disabled.")

    def get_smart_order(
        self,
        smart_order_id: str,
        smart_order_type: str = "GTT",
        segment: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        data = client.get_smart_order(
            segment=seg,
            smart_order_type=smart_order_type,
            smart_order_id=smart_order_id,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_smart_order_list(
        self,
        segment: str | None = None,
        smart_order_type: str | None = None,
        status: str | None = None,
        page: int = 0,
        page_size: int = 10,
        start_date_time: str | None = None,
        end_date_time: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        kwargs: dict[str, Any] = {"page": page, "page_size": page_size}
        if segment:
            kwargs["segment"] = segment
        if smart_order_type:
            kwargs["smart_order_type"] = smart_order_type
        if status:
            kwargs["status"] = status
        if start_date_time:
            kwargs["start_date_time"] = start_date_time
        if end_date_time:
            kwargs["end_date_time"] = end_date_time
        data = client.get_smart_order_list(**kwargs)
        return data if isinstance(data, dict) else {"raw": data}

    def create_smart_order(self, *args: Any, **kwargs: Any) -> None:
        raise ReadOnlyBrokerError("GrowwReadOnlyBroker is strictly read-only; create_smart_order is disabled.")

    def modify_smart_order(self, *args: Any, **kwargs: Any) -> None:
        raise ReadOnlyBrokerError("GrowwReadOnlyBroker is strictly read-only; modify_smart_order is disabled.")

    def cancel_smart_order(self, *args: Any, **kwargs: Any) -> None:
        raise ReadOnlyBrokerError("GrowwReadOnlyBroker is strictly read-only; cancel_smart_order is disabled.")

    def get_positions(self, segment: str | None = None) -> dict[str, Any]:
        client = self._ensure_client()
        if segment:
            data = client.get_positions_for_user(segment=segment)
        else:
            data = client.get_positions_for_user()
        return data if isinstance(data, dict) else {"raw": data}

    def get_position_for_symbol(
        self,
        trading_symbol: str,
        segment: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        data = client.get_position_for_trading_symbol(
            trading_symbol=trading_symbol,
            segment=seg,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_order_margin_details(
        self,
        orders: list[dict[str, Any]],
        segment: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        data = client.get_order_margin_details(
            segment=seg,
            orders=orders,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_ohlc(
        self,
        exchange_trading_symbols: str | tuple[str, ...],
        segment: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        seg = segment or client.SEGMENT_CASH
        data = client.get_ohlc(
            exchange_trading_symbols=exchange_trading_symbols,
            segment=seg,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_option_chain(
        self,
        underlying: str,
        expiry_date: str,
        exchange: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        ex = exchange or client.EXCHANGE_NSE
        data = client.get_option_chain(
            exchange=ex,
            underlying=underlying,
            expiry_date=expiry_date,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_greeks(
        self,
        underlying: str,
        trading_symbol: str,
        expiry: str,
        exchange: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        ex = exchange or client.EXCHANGE_NSE
        data = client.get_greeks(
            exchange=ex,
            underlying=underlying,
            trading_symbol=trading_symbol,
            expiry=expiry,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_historical_candles(
        self,
        groww_symbol: str,
        start_time: str,
        end_time: str,
        candle_interval: str = "5minute",
        exchange: str | None = None,
        segment: str | None = None,
        timeout: int | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        ex = exchange or client.EXCHANGE_NSE
        seg = segment or client.SEGMENT_CASH
        data = client.get_historical_candles(
            exchange=ex,
            segment=seg,
            groww_symbol=groww_symbol,
            start_time=start_time,
            end_time=end_time,
            candle_interval=candle_interval,
            timeout=timeout,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_expiries(
        self,
        underlying_symbol: str,
        year: int | None = None,
        month: int | None = None,
        exchange: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        ex = exchange or client.EXCHANGE_NSE
        kwargs: dict[str, Any] = {
            "exchange": ex,
            "underlying_symbol": underlying_symbol,
        }
        if year is not None:
            kwargs["year"] = year
        if month is not None:
            kwargs["month"] = month
        data = client.get_expiries(**kwargs)
        return data if isinstance(data, dict) else {"raw": data}

    def get_contracts(
        self,
        underlying_symbol: str,
        expiry_date: str,
        exchange: str | None = None,
    ) -> dict[str, Any]:
        client = self._ensure_client()
        ex = exchange or client.EXCHANGE_NSE
        data = client.get_contracts(
            exchange=ex,
            underlying_symbol=underlying_symbol,
            expiry_date=expiry_date,
        )
        return data if isinstance(data, dict) else {"raw": data}

    def get_user_profile(self) -> dict[str, Any]:
        client = self._ensure_client()
        data = client.get_user_profile()
        return data if isinstance(data, dict) else {"raw": data}

    def place_order(self, *args: Any, **kwargs: Any) -> None:
        raise ReadOnlyBrokerError("GrowwReadOnlyBroker is strictly read-only; orders are disabled.")
