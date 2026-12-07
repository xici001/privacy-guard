from __future__ import annotations

import numpy as np
import pytest

from privacy_guard import overlay
from privacy_guard.config import Config


def test_blur_image_shape_and_dim():
    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
    image = overlay.make_blur_image(frame, scale=0.12, dim=0.45)
    assert image.size == (640, 480)
    assert image.mode == "RGB"
    arr = np.asarray(image)
    assert arr.dtype == np.uint8
    # 变暗后整体亮度应明显下降
    original_mean = float(frame.mean())
    assert float(arr.mean()) < original_mean * 0.75


def test_blur_smooths_high_frequency_detail():
    """黑白棋盘格经过模糊后应变成接近灰色，而不是保留硬边。"""
    checker = np.zeros((240, 320, 3), dtype=np.uint8)
    checker[::2, ::2] = 255
    checker[1::2, 1::2] = 255
    image = overlay.make_blur_image(checker, scale=0.1, dim=0.0)
    arr = np.asarray(image).astype(np.float32)
    # 相邻像素差值应显著小于原图的 ±255
    diffs = np.abs(np.diff(arr, axis=1))
    assert float(diffs.mean()) < 30.0


def test_grab_virtual_screen_matches_virtual_screen():
    x, y, w, h = overlay.virtual_screen()
    shot = overlay.grab_virtual_screen((x, y, w, h))
    if shot is None:
        pytest.skip("当前会话无法截屏（可能处于锁屏或安全桌面）")
    assert shot.shape[1] == w
    assert shot.shape[0] == h
    assert shot.dtype == np.uint8


def test_toast_and_overlay_construct_without_display():
    import tkinter as tk

    from privacy_guard.overlay import BlurOverlay, Toast

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("无图形会话，跳过 UI 构造测试")
    root.withdraw()
    try:
        toast = Toast(root)
        toast.show("测试提示", 0.2)
        overlay_instance = BlurOverlay(root, Config(), on_dismiss=lambda: None)
        # 用很小的矩形替换整屏，避免测试时遮挡真实桌面
        original_virtual = overlay.virtual_screen
        original_primary = overlay.primary_screen
        overlay.virtual_screen = lambda: (20, 20, 420, 300)  # type: ignore[assignment]
        overlay.primary_screen = lambda: (420, 300)  # type: ignore[assignment]
        try:
            overlay_instance.show("单元测试")
            for _ in range(12):
                root.update()
                root.after(30)
                root.update_idletasks()
            assert overlay_instance.visible
        finally:
            overlay_instance.hide()
            overlay.virtual_screen = original_virtual  # type: ignore[assignment]
            overlay.primary_screen = original_primary  # type: ignore[assignment]
        assert not overlay_instance.visible
    finally:
        root.destroy()
