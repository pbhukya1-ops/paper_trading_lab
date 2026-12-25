# Groww Python SDK (`growwapi`) Notes

## Verified Client & Methods
- Client: `from growwapi import GrowwAPI` -> `GrowwAPI(token)`
- Token helper in project: `brokers.token_manager.resolve_groww_token(env)`
- Verified available methods: `get_expiries`, `get_historical_candles`, `get_ltp`
- Not present in current check: `get_holdings`

## Symbol Conventions
- Index / Equity: `NSE-NIFTY`, `BSE-SENSEX`, `NSE-WIPRO`
- Futures: `<EXCHANGE>-<SYMBOL>-<DDMmmYY>-FUT`
- Options: `<EXCHANGE>-<SYMBOL>-<DDMmmYY>-<STRIKE>-<CE|PE>`

## Project Workflow Rules
- Keep `.env` parsing safe from unquoted special characters (`$`, `(`, `)`) when sourcing in shell.
- Keep `eod_carry.py` (`EOD_CARRY_HOLD`) as the default EOD guard before enabling strategy experiments in `run_tuned_backtest.py`.
