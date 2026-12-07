from __future__ import annotations

import json

from privacy_guard.config import Config
from privacy_guard.security import (
    clear_pin,
    has_pin,
    hash_pin,
    set_pin,
    valid_pin_format,
    verify_pin,
)


def test_set_and_verify_pin():
    cfg = Config()
    assert not has_pin(cfg)
    assert verify_pin(cfg, "anything") is True, "未设置密码时应放行"

    set_pin(cfg, "2468")
    assert has_pin(cfg)
    assert len(cfg.dismiss_pin_hash) == 64
    assert cfg.dismiss_pin_hash != "2468"
    assert verify_pin(cfg, "2468")
    assert not verify_pin(cfg, "1357")


def test_salt_changes_between_settings():
    cfg = Config()
    set_pin(cfg, "1111")
    first = (cfg.dismiss_pin_hash, cfg.dismiss_pin_salt)
    set_pin(cfg, "1111")
    second = (cfg.dismiss_pin_hash, cfg.dismiss_pin_salt)
    assert first != second, "每次设置都应生成新的盐"


def test_clear_pin():
    cfg = Config()
    set_pin(cfg, "4321")
    clear_pin(cfg)
    assert not has_pin(cfg)
    assert verify_pin(cfg, "4321") is True


def test_hash_is_deterministic_for_same_salt():
    assert hash_pin("1234", "abc") == hash_pin("1234", "abc")
    assert hash_pin("1234", "abc") != hash_pin("1234", "abd")


def test_pin_format():
    assert valid_pin_format("1234")
    assert valid_pin_format("12345678")
    assert not valid_pin_format("123")
    assert not valid_pin_format("123456789")
    assert not valid_pin_format("12a4")


def test_incomplete_pin_data_is_cleared(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"dismiss_pin_hash": "a" * 64, "dismiss_pin_salt": ""}), encoding="utf-8")
    cfg = Config.load(path)
    assert not has_pin(cfg)


def test_pin_survives_config_roundtrip(tmp_path):
    path = tmp_path / "config.json"
    cfg = Config()
    set_pin(cfg, "9876")
    cfg.save(path)
    loaded = Config.load(path)
    assert has_pin(loaded)
    assert verify_pin(loaded, "9876")
    assert not verify_pin(loaded, "0000")
