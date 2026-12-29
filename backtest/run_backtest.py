from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from datetime import datetime, time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backtest.cost_model import CostConfig, CostModel
from backtest.engine import BacktestEngine
from backtest.models import BarEvent, Direction, SignalEvent, TradeRecord
from strategies.mtf_filter import check_mtf_gate, compute_mtf_series
from strategies.registry import STRATEGY_REGISTRY, get_strategy

_DYNAMIC_LEVEL_RE = re.compile(r"_[hl]\d+(?:\.\d+)?")


def normalize_reason(action: str, reason: str) -> str:
    cleaned = _DYNAMIC_LEVEL_RE.sub("", (reason or action).strip())
    return f"{action}:{cleaned}"


def parse_hhmm(value: str) -> time:
    hh, mm = value.strip().split(":")
    return time(int(hh), int(mm))


def compute_causal_15m_trends(bars: Sequence[BarEvent], min_bars: int = 15) -> List[str]:
    snaps = compute_mtf_series(bars, min_bars_map={15: min_bars})
    return [s["15m"] for s in snaps]


def summarize_days(trades: Sequence[TradeRecord]) -> Dict[str, Any]:
    if not trades:
        return {
            "active_days": 0, "green": 0, "red": 0, "max_per_day": 0,
            "avg_day_pnl": 0.0, "best_day": 0.0, "worst_day": 0.0,
        }
    day_pnl: Dict[object, float] = defaultdict(float)
    day_cnt: Dict[object, int] = defaultdict(int)
    for t in trades:
        d = t.entry_time.date()
        day_pnl[d] += t.net_pnl
        day_cnt[d] += 1
    vals = list(day_pnl.values())
    return {
        "active_days": len(vals),
        "green": sum(1 for v in vals if v > 0),
        "red": sum(1 for v in vals if v <= 0),
        "max_per_day": max(day_cnt.values()),
        "avg_day_pnl": round(sum(vals) / len(vals), 1),
        "best_day": round(max(vals), 1),
        "worst_day": round(min(vals), 1),
    }


def load_csv(path: Path, symbol: str = "NIFTY") -> Tuple[List[BarEvent], List[Dict[str, Any]]]:
    bars: List[BarEvent] = []
    candles: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            ts_raw = row["timestamp"].strip()
            o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
            v = float(row.get("volume", 0) or 0)
            bars.append(BarEvent(datetime.fromisoformat(ts_raw), o, h, l, c, v, symbol=symbol))
            candles.append({"timestamp": ts_raw, "open": o, "high": h, "low": l, "close": c, "volume": v})
    return bars, candles


def make_strategy_adapter(
    strategy_name: str,
    candles: List[Dict[str, Any]],
    qty: int,
    mtf_snaps: Optional[List[Dict[str, Any]]] = None,
    mtf_trends: Optional[List[str]] = None,
    mtf_mode: str = "off",
    min_range_ratio: float = 0.0,
):
    strategy = get_strategy(strategy_name)

    def adapter(closed_bars: Sequence[BarEvent]) -> SignalEvent:
        idx = len(closed_bars)
        last = closed_bars[-1]
        sig = strategy.evaluate(candles[:idx], context=None)
        action = (sig.action or "HOLD").strip().upper()
        reason = (sig.reason or action).strip()
        sl_pts = float(sig.sl_points) if sig.sl_points and sig.sl_points > 0 else None
        tp_pts = float(sig.tp_points) if sig.tp_points and sig.tp_points > 0 else None

        if action in ("BUY", "SELL") and min_range_ratio > 0 and idx >= 21:
            prev_ranges = [b.high - b.low for b in closed_bars[-21:-1]]
            avg_rng = sum(prev_ranges) / len(prev_ranges)
            cur_rng = last.high - last.low
            if avg_rng > 0 and cur_rng < min_range_ratio * avg_rng:
                return SignalEvent(
                    last.timestamp, last.symbol, Direction.NO_ACTION,
                    rejection_reasons=["QUALITY:low_range_chop"],
                    meta={"strategy": sig.strategy, **(sig.meta or {})},
                )

        if action in ("BUY", "SELL") and mtf_mode != "off":
            snap: Optional[Dict[str, Any]] = None
            if mtf_snaps is not None:
                snap = mtf_snaps[idx - 1]
            elif mtf_trends is not None:
                t = mtf_trends[idx - 1]
                snap = {"15m": t, "30m": t, "60m": t, "score": 3 if t == "BULLISH" else (-3 if t == "BEARISH" else 0)}
            if snap is not None:
                ok, block_reason = check_mtf_gate(action, snap, mode=mtf_mode, strategy_name=strategy_name)
                if not ok:
                    return SignalEvent(
                        last.timestamp, last.symbol, Direction.NO_ACTION,
                        rejection_reasons=[block_reason],
                        meta={"strategy": sig.strategy, "mtf": snap, **(sig.meta or {})},
                    )

        if action == "BUY":
            return SignalEvent(
                last.timestamp, last.symbol, Direction.LONG, qty=qty,
                entry_hint=last.close,
                stop_loss=(last.close - sl_pts) if sl_pts else None,
                target=(last.close + tp_pts) if tp_pts else None,
                meta={"strategy": sig.strategy, "reason": reason, **(sig.meta or {})},
            )
        if action == "SELL":
            return SignalEvent(
                last.timestamp, last.symbol, Direction.SHORT, qty=qty,
                entry_hint=last.close,
                stop_loss=(last.close + sl_pts) if sl_pts else None,
                target=(last.close - tp_pts) if tp_pts else None,
                meta={"strategy": sig.strategy, "reason": reason, **(sig.meta or {})},
            )
        if action == "EXIT":
            return SignalEvent(
                last.timestamp, last.symbol, Direction.NO_ACTION,
                rejection_reasons=[normalize_reason(action, reason)],
                meta={"strategy": sig.strategy, "exit_signal": True, **(sig.meta or {})},
            )
        return SignalEvent(
            last.timestamp, last.symbol, Direction.NO_ACTION,
            rejection_reasons=[normalize_reason(action, reason)],
            meta={"strategy": sig.strategy, **(sig.meta or {})},
        )

    return adapter


def run_one(
    strategy_name: str,
    bars: Sequence[BarEvent],
    candles: List[Dict[str, Any]],
    qty: int,
    cash: float,
    cost_model: CostModel,
    entry_cutoff: Optional[time],
    square_off_time: Optional[time],
    max_daily_loss: Optional[float],
    max_trades_per_day: Optional[int] = None,
    max_consec_losses: Optional[int] = None,
    sl_cooldown_bars: int = 0,
    mtf_snaps: Optional[List[Dict[str, Any]]] = None,
    mtf_trends: Optional[List[str]] = None,
    mtf_mode: str = "off",
    min_range_ratio: float = 0.0,
):
    engine = BacktestEngine(
        decision_fn=make_strategy_adapter(
            strategy_name, candles, qty=qty,
            mtf_snaps=mtf_snaps, mtf_trends=mtf_trends,
            mtf_mode=mtf_mode, min_range_ratio=min_range_ratio,
        ),
        initial_cash=cash,
        cost_model=cost_model,
        entry_cutoff=entry_cutoff,
        square_off_time=square_off_time,
        max_daily_loss=max_daily_loss,
        max_trades_per_day=max_trades_per_day,
        max_consec_losses=max_consec_losses,
        sl_cooldown_bars=sl_cooldown_bars,
    )
    return engine.run(bars)


def main() -> None:
    parser = argparse.ArgumentParser(description="Event-driven backtest with universal 15m/30m/60m MTF & quality rules.")
    parser.add_argument("--strategy", default="auto_adaptive", choices=sorted(STRATEGY_REGISTRY.keys()))
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--csv", default="logs/nifty_5min_norm.csv")
    parser.add_argument("--symbol", default="NIFTY")
    parser.add_argument("--qty", type=int, default=25, help="25=legacy comparison; use 65 for 2026 NIFTY futures lot or 33 for ATM option proxy")
    parser.add_argument("--cash", type=float, default=100_000.0)
    parser.add_argument("--slippage", type=float, default=1.0)
    parser.add_argument("--brokerage", type=float, default=0.0)
    parser.add_argument("--stt-sell-pct", type=float, default=0.0)
    parser.add_argument("--exchange-txn-pct", type=float, default=0.0)
    parser.add_argument("--stamp-buy-pct", type=float, default=0.0)
    parser.add_argument("--gst-pct", type=float, default=0.0)
    parser.add_argument("--entry-cutoff", default="14:45")
    parser.add_argument("--square-off", default="15:15")
    parser.add_argument("--allow-overnight", action="store_true")
    parser.add_argument("--max-daily-loss", type=float, default=3000.0)
    parser.add_argument("--max-trades-day", type=int, default=3)
    parser.add_argument("--max-consec-loss", type=int, default=2)
    parser.add_argument("--sl-cooldown", type=int, default=3)
    parser.add_argument("--unrestricted", action="store_true")
    parser.add_argument("--mtf-mode", default="adaptive", choices=["off", "adaptive", "no_counter", "consensus", "aligned", "strict"])
    parser.add_argument("--min-range-ratio", type=float, default=0.0)
    args = parser.parse_args()

    csv_path = Path(args.csv)
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV not found: {csv_path}")

    bars, candles = load_csv(csv_path, symbol=args.symbol)
    mtf_snaps = None if args.mtf_mode == "off" else compute_mtf_series(bars)
    cost_model = CostModel(
        CostConfig(
            slippage_points=args.slippage,
            brokerage_per_order=args.brokerage,
            stt_sell_pct=args.stt_sell_pct,
            exchange_txn_pct=args.exchange_txn_pct,
            sebi_pct=0.0,
            stamp_duty_buy_pct=args.stamp_buy_pct,
            gst_pct=args.gst_pct,
        )
    )
    entry_cutoff = None if args.allow_overnight else parse_hhmm(args.entry_cutoff)
    square_off_time = None if args.allow_overnight else parse_hhmm(args.square_off)
    max_loss = None if args.unrestricted else args.max_daily_loss
    max_trd = None if args.unrestricted else args.max_trades_day
    max_csl = None if args.unrestricted else args.max_consec_loss
    cooldown = 0 if args.unrestricted else args.sl_cooldown
    q_tag = f" rng>={args.min_range_ratio}" if args.min_range_ratio > 0 else ""
    label = ("unrestricted" if args.unrestricted else f"cap={max_trd}/d csl={max_csl} cd={cooldown}b loss={max_loss:.0f}") + f" mtf={args.mtf_mode}{q_tag}"

    if args.all:
        print(f"=== ALL | {args.csv} | qty={args.qty} | {label} ===")
        print(f"{'STRATEGY':16s} {'TRD':>3s} {'WIN%':>5s} {'NET':>7s} {'PF':>4s} {'G/R':>5s} {'MAX':>3s} {'R':>5s}")
        print("-" * 55)
        for name in sorted(STRATEGY_REGISTRY.keys()):
            try:
                res = run_one(
                    name, bars, candles, args.qty, args.cash, cost_model,
                    entry_cutoff, square_off_time, max_loss, max_trd, max_csl, cooldown,
                    mtf_snaps=mtf_snaps, mtf_mode=args.mtf_mode, min_range_ratio=args.min_range_ratio,
                )
                m = res.metrics
                d = summarize_days(res.trades)
                gr = f"{d['green']}/{d['red']}"
                print(
                    f"{name:16s} {int(m['total_trades']):3d} {m['win_rate_pct']:5.1f} "
                    f"{m['net_pnl']:7.0f} {m['profit_factor']:4.2f} "
                    f"{gr:>5s} {d['max_per_day']:3d} {m['avg_r']:5.2f}"
                )
            except Exception as exc:
                print(f"{name:16s} ERROR: {exc}")
        return

    res = run_one(
        args.strategy, bars, candles, args.qty, args.cash, cost_model,
        entry_cutoff, square_off_time, max_loss, max_trd, max_csl, cooldown,
        mtf_snaps=mtf_snaps, mtf_mode=args.mtf_mode, min_range_ratio=args.min_range_ratio,
    )
    d = summarize_days(res.trades)
    print(f"=== BACKTEST: {args.strategy} | qty={args.qty} | {label} ===")
    for k, v in res.metrics.items():
        print(f"  {k}: {v}")
    print("\n=== DAILY SUMMARY ===")
    for k, v in d.items():
        print(f"  {k}: {v}")
    print("\n=== TOP 10 REJECTION GATES ===")
    for gate, count in list(res.gate_rejections.items())[:10]:
        print(f"  {gate}: {count}")
    print(f"\n=== TRADES (last 10 of {len(res.trades)}) ===")
    for t in res.trades[-10:]:
        print(
            f"  {t.entry_time.strftime('%m-%d %H:%M')} {t.direction.value:5s} "
            f"net={t.net_pnl:+.0f} R={t.r_multiple} {t.exit_reason}"
        )


if __name__ == "__main__":
    main()
