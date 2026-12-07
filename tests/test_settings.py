from __future__ import annotations

import json
import tkinter as tk

import pytest

from privacy_guard.config import Config
from privacy_guard.security import set_pin
from privacy_guard.settings import PinDialog, SettingsWindow


def test_settings_apply_and_save(root, tmp_path):
    cfg = Config()
    path = tmp_path / "config.json"
    saved: list[bool] = []
    win = SettingsWindow(root, cfg, path, on_saved=lambda: saved.append(True))
    try:
        win.owner_threshold.set(0.33)
        win.trigger_seconds.set(1.25)
        win.clear_seconds.set(4.0)
        win.overlay_dim.set(0.6)
        win.sound.set(False)
        win._apply()
        assert cfg.owner_threshold == 0.33
        assert cfg.trigger_seconds == 1.25
        assert cfg.clear_seconds == 4.0
        assert cfg.overlay_dim == 0.6
        assert cfg.sound is False

        win._save()
        assert saved == [True]
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["owner_threshold"] == 0.33
        assert data["overlay_dim"] == 0.6
    finally:
        win.close()


def test_settings_restore_defaults(root, tmp_path):
    cfg = Config(owner_threshold=0.6, trigger_seconds=2.0, overlay_dim=0.8)
    win = SettingsWindow(root, cfg, tmp_path / "config.json", on_saved=lambda: None)
    try:
        win._restore_defaults()
        assert win.owner_threshold.get() == pytest.approx(Config().owner_threshold)
        assert win.trigger_seconds.get() == pytest.approx(Config().trigger_seconds)
        assert win.overlay_dim.get() == pytest.approx(Config().overlay_dim)
    finally:
        win.close()


def test_settings_clamps_out_of_range_values(root, tmp_path):
    cfg = Config()
    win = SettingsWindow(root, cfg, tmp_path / "config.json", on_saved=lambda: None)
    try:
        win.overlay_dim.set(5.0)
        win.trigger_seconds.set(-2.0)
        win._apply()
        assert cfg.overlay_dim == 0.9
        assert cfg.trigger_seconds == 0.0
    finally:
        win.close()


def test_settings_toggles_owner_verification(root, tmp_path):
    cfg = Config()
    win = SettingsWindow(root, cfg, tmp_path / "config.json", on_saved=lambda: None)
    try:
        win.dismiss_requires_owner.set(True)
        win._apply()
        assert cfg.dismiss_requires_owner is True
        win.dismiss_requires_owner.set(False)
        win._apply()
        assert cfg.dismiss_requires_owner is False
    finally:
        win.close()


def test_pin_dialog_passes_without_pin(root):
    assert PinDialog.ask(root, Config()) is True


def test_pin_dialog_accepts_correct_pin(root):
    cfg = Config()
    set_pin(cfg, "2468")

    def type_pin() -> None:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        assert dialogs, "密码对话框没有出现"
        dialog = dialogs[-1]
        entries = [w for w in dialog.winfo_children() if w.winfo_class() == "TEntry"]
        assert entries
        entries[0].insert(0, "2468")
        entries[0].event_generate("<Return>")

    root.after(200, type_pin)
    assert PinDialog.ask(root, cfg) is True
