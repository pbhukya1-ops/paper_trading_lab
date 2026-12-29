from __future__ import annotations

import csv, json, math, os
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from backtest.cost_model import CostConfig, CostModel

CSV_HEADERS = [
    "open_ts", "close_ts", "event", "spot_side", "spot_entry", "spot_exit",
    "spot_qty", "spot_pnl", "option_type", "trading_symbol", "strike_price",
    "expiry_date", "opt_qty", "entry_ltp", "exit_ltp", "entry_fill",
    "exit_fill", "slippage_pts", "gross_pnl", "fees", "net_pnl", "status",
]
CLOSE_EVENTS = {"SL_HIT", "TP_HIT", "EXIT_CLOSE", "EOD_SQUARE_OFF", "AUTO_SQUARE_OFF", "SQUARE_OFF", "CLOSED"}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _pos_float(val: Any) -> Optional[float]:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if (num > 0 and math.isfinite(num)) else None


def _json_safe(val: Any) -> Any:
    if isinstance(val, dict):
        return {str(k): _json_safe(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_json_safe(v) for v in val]
    if hasattr(val, "item") and callable(val.item):
        return _json_safe(val.item())
    return val if isinstance(val, (str, int, float, bool)) or val is None else str(val)


def default_cost_model() -> CostModel:
    b = CostConfig()
    return CostModel(CostConfig(
        slippage_points=_env_float("OPTION_SLIPPAGE_PTS", 1.5),
        brokerage_per_order=_env_float("OPT_BROKERAGE_PER_ORDER", b.brokerage_per_order),
        stt_sell_pct=_env_float("OPT_STT_SELL_PCT", b.stt_sell_pct),
        exchange_txn_pct=_env_float("OPT_EXCHANGE_TXN_PCT", b.exchange_txn_pct),
        sebi_pct=_env_float("OPT_SEBI_PCT", b.sebi_pct),
        stamp_duty_buy_pct=_env_float("OPT_STAMP_DUTY_BUY_PCT", b.stamp_duty_buy_pct),
        gst_pct=_env_float("OPT_GST_PCT", b.gst_pct),
    ))


class OptionPnLTracker:
    def __init__(
        self,
        csv_path: str | Path = "logs/option_paper_trades.csv",
        state_path: str | Path = "logs/option_paper_state.json",
        lots: Optional[int] = None,
        cost_model: Optional[CostModel] = None,
        load_df_fn: Optional[Callable[[Any], Any]] = None,
        find_opt_fn: Optional[Callable[..., Any]] = None,
        get_ltp_fn: Optional[Callable[[Any, Any], Any]] = None,
    ) -> None:
        self.csv_path, self.state_path = Path(csv_path), Path(state_path)
        self.lots = max(1, int(lots if lots is not None else os.getenv("OPTION_TRACK_LOTS", "1")))
        self.cost_model = cost_model or default_cost_model()
        self._load_df_fn, self._find_opt_fn, self._get_ltp_fn = load_df_fn, find_opt_fn, get_ltp_fn

    def _helpers(self):
        if self._load_df_fn and self._find_opt_fn and self._get_ltp_fn:
            return self._load_df_fn, self._find_opt_fn, self._get_ltp_fn
        from options_helper import find_atm_option, get_option_ltp, load_instruments_daily
        return self._load_df_fn or load_instruments_daily, self._find_opt_fn or find_atm_option, self._get_ltp_fn or get_option_ltp

    def _read_state(self) -> Optional[Dict[str, Any]]:
        if not self.state_path.exists():
            return None
        try:
            d = json.loads(self.state_path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else None
        except Exception:
            return None

    def _write_state(self, state: Dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(_json_safe(state), indent=2), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _clear_state(self) -> None:
        try:
            self.state_path.unlink(missing_ok=True)
        except OSError:
            pass

    def _append_row(self, row: Dict[str, Any]) -> None:
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        need_hdr = not self.csv_path.exists() or self.csv_path.stat().st_size == 0
        with self.csv_path.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=CSV_HEADERS)
            if need_hdr:
                w.writeheader()
            w.writerow({k: row.get(k, "") for k in CSV_HEADERS})

    def handle_event(self, event_data: Dict[str, Any], api_client: Any) -> Optional[Dict[str, Any]]:
        ev = str(event_data.get("event") or "").upper()
        if ev == "OPENED":
            return self.on_open(event_data, api_client)
        return self.on_close(event_data, api_client) if ev in CLOSE_EVENTS else None

    def on_open(self, event_data: Dict[str, Any], api_client: Any) -> Optional[Dict[str, Any]]:
        spot_side = str(event_data.get("side") or "BUY").upper()
        candle_ts = str(event_data.get("candle_ts") or "")
        prev = self._read_state()
        if prev and candle_ts and prev.get("candle_ts") == candle_ts and prev.get("spot_side") == spot_side:
            return prev
        if prev:
            self._append_row({**{k: prev.get(k, "") for k in CSV_HEADERS}, "close_ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "event": "ORPHANED_REPLACED", "status": "UNCLOSED_REPLACED"})
            self._clear_state()
        spot_entry = _pos_float(event_data.get("entry_price"))
        if api_client is None or spot_entry is None:
            print("[OPT-TRACK] open skip: missing api/spot_entry")
            return None
        opt_type = "CE" if spot_side in ("BUY", "LONG") else "PE"
        load_df, find_opt, get_ltp = self._helpers()
        opt = find_opt(load_df(api_client), spot_price=spot_entry, option_type=opt_type)
        if not opt:
            print(f"[OPT-TRACK] open skip: ATM {opt_type} not found at {spot_entry}")
            return None
        opt_safe = _json_safe(dict(opt))
        lot_size = int(float(opt_safe.get("lot_size") or 0))
        opt_qty = lot_size * self.lots if lot_size > 0 else 0
        try:
            entry_ltp = _pos_float(get_ltp(api_client, opt_safe))
        except Exception as exc:
            print(f"[OPT-TRACK] entry ltp err: {exc}")
            entry_ltp = None
        entry_fill = round(self.cost_model.apply_slippage(entry_ltp, "BUY"), 2) if (entry_ltp and opt_qty > 0) else None
        entry_fees = self.cost_model.estimate_fees(entry_fill, opt_qty, "BUY") if entry_fill is not None else None
        state = {
            "open_ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "candle_ts": candle_ts, "spot_side": spot_side, "spot_entry": spot_entry,
            "spot_qty": event_data.get("qty", ""), "option_type": opt_type,
            "trading_symbol": opt_safe.get("trading_symbol", ""),
            "strike_price": opt_safe.get("strike_price", ""),
            "expiry_date": opt_safe.get("expiry_date", ""),
            "opt_qty": opt_qty, "entry_ltp": entry_ltp, "entry_fill": entry_fill,
            "entry_fees": entry_fees, "slippage_pts": self.cost_model.config.slippage_points,
            "opt": opt_safe,
        }
        self._write_state(state)
        print(f"[OPT-TRACK] OPEN {state['trading_symbol']} qty={opt_qty} ltp={entry_ltp} fill={entry_fill}")
        return state

    def on_close(self, event_data: Dict[str, Any], api_client: Any) -> Optional[Dict[str, Any]]:
        state = self._read_state()
        if not state:
            return None
        _, _, get_ltp = self._helpers()
        exit_ltp = None
        if api_client is not None:
            try:
                exit_ltp = _pos_float(get_ltp(api_client, state.get("opt") or {}))
            except Exception as exc:
                print(f"[OPT-TRACK] exit ltp err: {exc}")
        opt_qty, entry_ltp = int(state.get("opt_qty") or 0), _pos_float(state.get("entry_ltp"))
        entry_fill, entry_fees = state.get("entry_fill"), state.get("entry_fees")
        exit_fill = total_fees = gross_pnl = net_pnl = ""
        if opt_qty <= 0:
            status = "MISSING_LOT_SIZE"
        elif entry_ltp is None and exit_ltp is None:
            status = "MISSING_BOTH_LTP"
        elif entry_ltp is None:
            status = "MISSING_ENTRY_LTP"
        elif exit_ltp is None:
            status = "MISSING_EXIT_LTP"
        else:
            if entry_fill is None:
                entry_fill = round(self.cost_model.apply_slippage(entry_ltp, "BUY"), 2)
                entry_fees = self.cost_model.estimate_fees(entry_fill, opt_qty, "BUY")
            exit_fill = round(self.cost_model.apply_slippage(exit_ltp, "SELL"), 2)
            total_fees = round(float(entry_fees or 0.0) + self.cost_model.estimate_fees(exit_fill, opt_qty, "SELL"), 2)
            gross_pnl = round((exit_ltp - entry_ltp) * opt_qty, 2)
            net_pnl = round((exit_fill - float(entry_fill)) * opt_qty - total_fees, 2)
            status = "OK"
        row = {
            "open_ts": state.get("open_ts", ""),
            "close_ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "event": str(event_data.get("event") or "").upper(),
            "spot_side": state.get("spot_side", ""), "spot_entry": state.get("spot_entry", ""),
            "spot_exit": event_data.get("exit_price", ""), "spot_qty": state.get("spot_qty", ""),
            "spot_pnl": event_data.get("pnl", ""), "option_type": state.get("option_type", ""),
            "trading_symbol": state.get("trading_symbol", ""), "strike_price": state.get("strike_price", ""),
            "expiry_date": state.get("expiry_date", ""), "opt_qty": opt_qty,
            "entry_ltp": "" if entry_ltp is None else entry_ltp,
            "exit_ltp": "" if exit_ltp is None else exit_ltp,
            "entry_fill": "" if entry_fill is None else entry_fill, "exit_fill": exit_fill,
            "slippage_pts": state.get("slippage_pts", self.cost_model.config.slippage_points),
            "gross_pnl": gross_pnl, "fees": total_fees, "net_pnl": net_pnl, "status": status,
        }
        self._append_row(row)
        self._clear_state()
        print(f"[OPT-TRACK] CLOSE {row['event']} {row['trading_symbol']} entry={row['entry_ltp']} exit={row['exit_ltp']} net={net_pnl} fees={total_fees} status={status}")
        return row


class OptionTrackerLogger:
    def __init__(self, inner: Any, tracker: OptionPnLTracker, api_getter: Callable[[], Any]) -> None:
        self._inner, self._tracker, self._api_getter = inner, tracker, api_getter

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def log_event(self, *args: Any, **kwargs: Any) -> Any:
        res = self._inner.log_event(*args, **kwargs) if self._inner is not None else None
        try:
            self._tracker.handle_event(kwargs, self._api_getter())
        except Exception as exc:
            print(f"[OPT-TRACK] skip: {exc}")
        return res
