from __future__ import annotations

import os

import cv2

from privacy_guard.config import Config


def test_defaults_are_resource_friendly():
    cfg = Config()
    assert 0 <= cfg.cpu_threads <= 4
    assert cfg.detector_input_px <= 320
    assert cfg.low_power_mode is True
    assert cfg.idle_fps_limit < cfg.fps_limit
    assert cfg.preview_fps <= 10


def test_apply_runtime_limits_caps_opencv_threads():
    before = cv2.getNumThreads()
    try:
        cfg = Config(cpu_threads=2)
        info = cfg.apply_runtime_limits()
        assert info["opencv_threads"] == 2
        assert cv2.getNumThreads() == 2
    finally:
        cv2.setNumThreads(before)


def test_apply_runtime_limits_auto_uses_fraction_of_cores():
    before = cv2.getNumThreads()
    try:
        info = Config(cpu_threads=0).apply_runtime_limits()
        assert 1 <= info["opencv_threads"] <= 4
        assert info["opencv_threads"] == max(1, min(4, (os.cpu_count() or 4) // 4))
    finally:
        cv2.setNumThreads(before)


def test_apply_runtime_limits_sets_omp_env():
    Config(cpu_threads=1).apply_runtime_limits()
    assert os.environ["OMP_NUM_THREADS"] == "1"


def test_validate_clamps_resource_fields():
    cfg = Config(cpu_threads=99, detector_input_px=5000, idle_fps_limit=100.0, preview_fps=0.0)
    cfg.validate()
    assert cfg.cpu_threads == 8
    assert cfg.detector_input_px == 960
    assert cfg.idle_fps_limit == 10.0
    assert cfg.preview_fps == 1.0


def test_negative_cpu_threads_becomes_auto():
    cfg = Config(cpu_threads=-3)
    cfg.validate()
    assert cfg.cpu_threads == 0


def test_detector_downscales_and_maps_coordinates(engine):
    """320 输入检测出的框应换算回原图坐标，且与全尺寸检测基本一致。"""
    image = cv2.imread(str(__import__("conftest").OBAMA))
    assert image is not None
    big = cv2.resize(image, (1280, 960))  # 放大到 1280 宽，迫使检测器缩到 320
    detected = engine.detect(big)
    assert detected, "缩放输入后仍应检测到人脸"
    _row, hit = detected[0]
    x, y, w, h = hit.box
    assert 0 <= x < 1280 and 0 <= y < 960
    assert x + w <= 1280 + 2 and y + h <= 960 + 2
    # 人脸宽度应在合理比例内（原图里脸约占 1/4 宽）
    assert 180 < w < 900


def test_detector_skips_upscale_for_small_frames(engine):
    image = cv2.imread(str(__import__("conftest").OBAMA))
    small = cv2.resize(image, (240, 180))
    frame, scale = engine._prepare_input(small)
    assert scale == 1.0
    assert frame is small


def test_on_battery_returns_bool():
    from privacy_guard.winutil import on_battery

    assert isinstance(on_battery(), bool)


def test_memory_helpers_do_not_raise():
    from privacy_guard.winutil import process_private_mb, trim_working_set

    assert process_private_mb() >= 0
    assert isinstance(trim_working_set(), bool)
