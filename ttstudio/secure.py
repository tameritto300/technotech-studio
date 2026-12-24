"""تشفير التوكنز على القرص (Fernet) + قفل PIN بجلسات."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
KEY_FILE = DATA / ".key"
PREFIX = "enc:v1:"

SECRET_PATHS = [
    ("llm", "api_key"),
    ("search", "api_key"),
    ("publish", "youtube", "client_secret"),
    ("publish", "youtube", "refresh_token"),
    ("publish", "facebook", "page_access_token"),
    ("publish", "facebook", "user_access_token"),
    ("publish", "tiktok", "access_token"),
    ("publish", "tiktok", "refresh_token"),
    ("publish", "tiktok", "client_secret"),
]


def _key() -> bytes:
    DATA.mkdir(parents=True, exist_ok=True)
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes()
    k = Fernet.generate_key()
    KEY_FILE.write_bytes(k)
    try:
        os.chmod(KEY_FILE, 0o600)
    except OSError:
        pass
    return k


def _fernet() -> Fernet:
    return Fernet(_key())


def encrypt(value: str) -> str:
    if not isinstance(value, str) or not value or value.startswith(PREFIX):
        return value
    return PREFIX + _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def _walk_set(cfg: dict, path: tuple[str, ...], fn) -> None:
    node = cfg
    for key in path[:-1]:
        if not isinstance(node.get(key), dict):
            return
        node = node[key]
    if isinstance(node.get(path[-1]), str):
        node[path[-1]] = fn(node[path[-1]])


def encrypt_config(cfg: dict) -> dict:
    for p in SECRET_PATHS:
        _walk_set(cfg, p, encrypt)
    return cfg


def decrypt_config(cfg: dict) -> dict:
    for p in SECRET_PATHS:
        _walk_set(cfg, p, decrypt)
    return cfg


# ------------------------------------------------------------------ PIN
def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pin.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        algo, salt_hex, hash_hex = (stored or "").split("$")
        if algo != "scrypt":
            return False
        h = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt_hex), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


# --------------------------------------------------------------- جلسات
SESSIONS: dict[str, float] = {}
SESSION_TTL = 12 * 3600


def new_session() -> str:
    tok = secrets.token_urlsafe(24)
    SESSIONS[tok] = time.time() + SESSION_TTL
    return tok


def session_ok(tok: str | None) -> bool:
    if not tok:
        return False
    exp = SESSIONS.get(tok)
    if not exp:
        return False
    if exp < time.time():
        SESSIONS.pop(tok, None)
        return False
    return True


def drop_session(tok: str | None) -> None:
    if tok:
        SESSIONS.pop(tok, None)
