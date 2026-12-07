"""解除遮挡密码：加盐 SHA-256。

这只是给“坐在你电脑前顺手点掉遮罩”的人增加一道门槛，不是加密安全边界：
能改 config.json 的人依然可以清掉哈希。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from .config import Config

PIN_MIN_LEN = 4
PIN_MAX_LEN = 8


def new_salt() -> str:
    return secrets.token_hex(16)


def hash_pin(pin: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{pin}".encode("utf-8")).hexdigest()


def valid_pin_format(pin: str) -> bool:
    return pin.isascii() and pin.isdigit() and PIN_MIN_LEN <= len(pin) <= PIN_MAX_LEN


def set_pin(cfg: Config, pin: str) -> None:
    if not pin:
        clear_pin(cfg)
        return
    salt = new_salt()
    cfg.dismiss_pin_salt = salt
    cfg.dismiss_pin_hash = hash_pin(pin, salt)


def clear_pin(cfg: Config) -> None:
    cfg.dismiss_pin_hash = ""
    cfg.dismiss_pin_salt = ""


def has_pin(cfg: Config) -> bool:
    return bool(cfg.dismiss_pin_hash and cfg.dismiss_pin_salt)


def verify_pin(cfg: Config, pin: str) -> bool:
    if not has_pin(cfg):
        return True
    return hmac.compare_digest(hash_pin(pin, cfg.dismiss_pin_salt), cfg.dismiss_pin_hash)
