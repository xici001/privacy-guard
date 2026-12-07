from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

import privacy_guard.demo as demo_module
from conftest import MERKEL, OBAMA
from privacy_guard.config import Config
from privacy_guard.demo import run_demo
from privacy_guard.detector import FaceEngine
from privacy_guard.owner import OwnerProfile
from privacy_guard.paths import MODELS_DIR


def _letterbox(path: Path, size=(640, 480)) -> np.ndarray:
    image = cv2.imread(str(path))
    assert image is not None
    h, w = image.shape[:2]
    scale = min(size[0] / w, size[1] / h)
    resized = cv2.resize(image, (int(w * scale), int(h * scale)))
    canvas = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    y0 = (size[1] - resized.shape[0]) // 2
    x0 = (size[0] - resized.shape[1]) // 2
    canvas[y0:y0 + resized.shape[0], x0:x0 + resized.shape[1]] = resized
    return canvas


def _make_profile(engine: FaceEngine) -> OwnerProfile:
    frame = _letterbox(OBAMA)
    row, _ = max(engine.detect(frame), key=lambda item: item[1].box[2] * item[1].box[3])
    profile = OwnerProfile(source="test")
    profile.add(engine.embedding(frame, row))
    return profile


def test_demo_alert_then_clear(tmp_path, capsys):
    engine = FaceEngine(Config(), MODELS_DIR)
    profile = _make_profile(engine)
    profile_path = tmp_path / "owner.npz"
    profile.save(profile_path, threshold=0.4)

    video_path = tmp_path / "demo.avi"
    writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (640, 480))
    if not writer.isOpened():
        pytest.skip("当前 OpenCV 不支持 MJPG 编码")
    owner_frame = _letterbox(OBAMA)
    stranger_frame = _letterbox(MERKEL)
    for _ in range(20):  # 2 秒主人
        writer.write(owner_frame)
    for _ in range(20):  # 2 秒陌生人 -> 触发
        writer.write(stranger_frame)
    for _ in range(40):  # 4 秒主人 -> 解除
        writer.write(owner_frame)
    writer.release()

    original_profile = demo_module.PROFILE_PATH
    demo_module.PROFILE_PATH = profile_path  # type: ignore[assignment]
    try:
        code = run_demo(Config(trigger_seconds=0.4, clear_seconds=2.5), video_path)
    finally:
        demo_module.PROFILE_PATH = original_profile  # type: ignore[assignment]

    out = capsys.readouterr().out
    assert code == 0
    assert "ALERT" in out
    assert "CLEAR" in out
    assert "告警 1 次" in out or "告警 2 次" in out
