import os
import sys
from dotenv import dotenv_values
from growwapi import GrowwAPI
from brokers.token_manager import resolve_groww_token
from options_helper import load_instruments_daily, find_atm_option, get_option_ltp


def get_groww_client():
    env_path = ".env"
    env = dict(os.environ)
    if os.path.exists(env_path):
        env.update({k: v for k, v in dotenv_values(env_path).items() if v is not None})

    token = resolve_groww_token(env, env_path=env_path)
    if not token:
        print("ERROR: Could not resolve Groww token from .env / token_manager.")
        sys.exit(1)
    return GrowwAPI(token)


def main():
    print("=== OPTIONS HELPER TEST ===")
    groww = get_groww_client()

    # 1. డైలీ క్యాచింగ్ టెస్ట్
    print("\n[1] Loading instruments (daily cache)...")
    df = load_instruments_daily(groww)
    print(f"Loaded {len(df)} instruments.")

    # 2. NIFTY స్పాట్ ధర (లేదా టెస్ట్ ధర)
    spot_price = float(os.getenv("TEST_SPOT_PRICE", "25340.0"))
    print(f"\n[2] Finding ATM options for NIFTY spot={spot_price} ...")

    for opt_type in ("CE", "PE"):
        opt = find_atm_option(df, spot_price=spot_price, option_type=opt_type)
        if not opt:
            print(f"  - {opt_type}: No matching contract found.")
            continue

        print(
            f"  - {opt_type}: {opt['trading_symbol']} | "
            f"strike={opt['strike_price']} | expiry={opt['expiry_date']} | "
            f"lot={opt['lot_size']}"
        )

        # 3. లైవ్ LTP చెక్
        try:
            ltp = get_option_ltp(groww, opt)
            print(f"    LTP = {ltp}")
        except Exception as e:
            print(f"    LTP error (market closed or API issue): {e}")

    print("\n=== TEST COMPLETE ===")


if __name__ == "__main__":
    main()
