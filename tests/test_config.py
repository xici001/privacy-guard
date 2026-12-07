from __future__ import annotations

import json
from pathlib import Path

from privacy_guard.config import Config


def test_defaults_when_missing(tmp_path: Path):
    cfg = Config.load(tmp_path / "nope.json")
    assert cfg.camera_index == 0
    assert 0.3 <= cfg.owner_threshold <= 0.9
    assert cfg.trigger_seconds > 0


def test_save_and_load_roundtrip(tmp_path: Path):
    path = tmp_path / "config.json"
    cfg = Config(camera_index=1, trigger_seconds=1.25, overlay_dim=0.6, hotkey_toggle="<ctrl>+<alt>+k")
    cfg.save(path)
    loaded = Config.load(path)
    assert loaded.camera_index == 1
    assert loaded.trigger_seconds == 1.25
    assert loaded.overlay_dim == 0.6
    assert loaded.hotkey_toggle == "<ctrl>+<alt>+k"


def test_partial_file_gets_defaults(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"camera_index": 2}), encoding="utf-8")
    cfg = Config.load(path)
    assert cfg.camera_index == 2
    assert cfg.fps_limit == Config().fps_limit


def test_unknown_fields_are_ignored(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"camera_index": 0, "future_option": True}), encoding="utf-8")
    cfg = Config.load(path)
    assert not hasattr(cfg, "future_option")


def test_values_are_clamped():
    cfg = Config(
        overlay_dim=5.0,
        overlay_blur_scale=-1,
        trigger_seconds=-3,
        fps_limit=999,
        log_level="LOUD",
        hotkey_dismiss="ctrl+u",
    )
    cfg.validate()
    assert cfg.overlay_dim == 0.9
    assert cfg.overlay_blur_scale == 0.02
    assert cfg.trigger_seconds == 0.0
    assert cfg.fps_limit == 30.0
    assert cfg.log_level == "INFO"
    assert cfg.hotkey_dismiss == "<ctrl>+<alt>+u"


def test_broken_json_falls_back(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text("{ this is not json", encoding="utf-8")
    cfg = Config.load(path)
    assert cfg.camera_index == 0
