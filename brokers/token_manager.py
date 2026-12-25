from pathlib import Path
from typing import Dict
import pyotp
from growwapi import GrowwAPI


def _is_placeholder(val: str) -> bool:
    s = (val or "").strip()
    return (not s) or ("REAL_TOKEN_HERE" in s) or ("your_" in s) or ("<YOUR_" in s) or ("<" in s) or (">" in s)


def _update_env_token(env_path: str, new_token: str) -> None:
    if not env_path:
        return
    p = Path(env_path)
    if not p.exists():
        return
    lines = p.read_text(encoding="utf-8").splitlines()
    updated = False
    new_lines = []
    for line in lines:
        if line.strip().startswith("GROWW_ACCESS_TOKEN="):
            new_lines.append(f"GROWW_ACCESS_TOKEN={new_token}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.append(f"GROWW_ACCESS_TOKEN={new_token}")
    p.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def resolve_groww_token(env: Dict[str, str], env_path: str = "", force_refresh: bool = False) -> str:
    token = (env.get("GROWW_ACCESS_TOKEN") or "").strip().strip("<>").strip()
    if not force_refresh and not _is_placeholder(token):
        return token

    api_key = (env.get("GROWW_API_KEY") or env.get("GROWW_TOTP_TOKEN") or "").strip()
    secret = (env.get("GROWW_SECRET") or env.get("GROWW_TOTP_SECRET") or "").strip()

    if api_key and secret and not _is_placeholder(api_key) and not _is_placeholder(secret):
        totp = pyotp.TOTP(secret).now()
        new_token = GrowwAPI.get_access_token(api_key=api_key, totp=totp)
        env["GROWW_ACCESS_TOKEN"] = new_token
        _update_env_token(env_path, new_token)
        return new_token

    raise RuntimeError(".env ఫైల్‌లో సరైన GROWW_API_KEY మరియు GROWW_SECRET (లేదా GROWW_ACCESS_TOKEN) సెట్ చేయండి.")
