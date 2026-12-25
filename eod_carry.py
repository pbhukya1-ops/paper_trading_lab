import os
import pathlib
from dataclasses import dataclass
from typing import Iterable, Set


@dataclass
class CarryDecision:
    allow_carry: bool
    carry_lots: int
    flatten_lots: int
    reason: str


def load_dotenv_if_missing(env_path: str | None = None) -> None:
    p = pathlib.Path(env_path or (pathlib.Path.home() / "paper_trading_lab/.env"))
    if not p.exists():
        return
    for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = ln.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        os.environ.setdefault(k, v)


def _parse_block_dates(raw: str) -> Set[str]:
    return {d.strip() for d in (raw or "").split(",") if d.strip()}


def evaluate_eod_carry(
    *,
    trade_date: str,
    open_lots: int,
    day_pnl: float,
    unrealized_pnl: float,
    block_dates: Iterable[str] | None = None,
) -> CarryDecision:
    load_dotenv_if_missing()
    if open_lots <= 0:
        return CarryDecision(False, 0, 0, "no_open_position")

    if os.getenv("ALLOW_CONDITIONAL_CARRY", "0") != "1":
        return CarryDecision(False, 0, open_lots, "carry_disabled")

    blocked = _parse_block_dates(os.getenv("CARRY_BLOCK_DATES", "")) | {
        d.strip() for d in (block_dates or []) if d.strip()
    }
    if trade_date in blocked:
        return CarryDecision(False, 0, open_lots, "expiry_or_event_blocked")

    if os.getenv("CARRY_REQUIRE_POSITIVE_DAY", "1") == "1" and day_pnl <= 0:
        return CarryDecision(False, 0, open_lots, "day_pnl_not_positive")

    min_unreal = float(os.getenv("CARRY_MIN_UNREALIZED_PNL", "30.0"))
    if unrealized_pnl < min_unreal:
        return CarryDecision(False, 0, open_lots, "unrealized_below_threshold")

    max_lots = max(0, int(os.getenv("MAX_CARRY_LOTS", "1")))
    carry_lots = min(open_lots, max_lots)
    flatten_lots = max(0, open_lots - carry_lots)
    if carry_lots == 0:
        return CarryDecision(False, 0, open_lots, "max_carry_lots_zero")

    return CarryDecision(True, carry_lots, flatten_lots, "conditional_carry_approved")
