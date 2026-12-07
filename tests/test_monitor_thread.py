from __future__ import annotations

import queue
import time

import cv2
import numpy as np

import privacy_guard.monitor as monitor_module
from conftest import MERKEL, OBAMA
from privacy_guard.config import Config
from privacy_guard.detector import FaceEngine
from privacy_guard.monitor import Monitor
from privacy_guard.owner import OwnerProfile
from privacy_guard.paths import MODELS_DIR


class FakeCapture:
    """按顺序吐帧的假摄像头。"""

    def __init__(self, frames: list[np.ndarray]):
        self.frames = frames
        self.index = 0
        self.released = False

    def read(self):
        if not self.frames:
            return False, None
        frame = self.frames[min(self.index, len(self.frames) - 1)]
        self.index += 1
        return True, frame.copy()

    def release(self) -> None:
        self.released = True

    def isOpened(self) -> bool:  # noqa: N802 - 兼容 cv2 接口
        return True


def _frame(path, size=(640, 480)) -> np.ndarray:
    image = cv2.imread(str(path))
    assert image is not None
    return cv2.resize(image, size)


def _owner_profile(engine: FaceEngine) -> OwnerProfile:
    image = _frame(OBAMA)
    detected = engine.detect(image)
    row, _hit = max(detected, key=lambda item: item[1].box[2] * item[1].box[3])
    profile = OwnerProfile(source="test")
    profile.add(engine.embedding(image, row))
    return profile


def _run_monitor(tmp_path, frames, expected_kind: str, timeout: float = 8.0) -> list[tuple]:
    cfg = Config(
        fps_limit=30.0,
        detect_interval=0.02,
        trigger_seconds=0.15,
        clear_seconds=0.2,
        cooldown_seconds=1.0,
        owner_threshold=0.4,
        show_preview=False,
    )
    engine = FaceEngine(cfg, MODELS_DIR)
    owner = _owner_profile(engine)
    events: "queue.Queue[tuple]" = queue.Queue()
    fake = FakeCapture(frames)

    original = monitor_module.open_camera
    monitor_module.open_camera = lambda *a, **k: fake  # type: ignore[assignment]
    monitor = Monitor(cfg, engine, owner, events)
    monitor.start()
    received: list[tuple] = []
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            try:
                event = events.get(timeout=0.2)
            except queue.Empty:
                continue
            received.append(event)
            if event[0] == expected_kind:
                break
    finally:
        monitor.stop()
        monitor.join(timeout=3.0)
        monitor_module.open_camera = original  # type: ignore[assignment]
    assert fake.released, "监控停止后应释放摄像头"
    return received


def test_monitor_alerts_on_stranger(tmp_path):
    frames = [_frame(OBAMA)] * 12 + [_frame(MERKEL)] * 40
    events = _run_monitor(tmp_path, frames, "alert")
    alert = [e for e in events if e[0] == "alert"]
    assert alert, f"应当发出告警事件，实际收到：{events}"
    assert "未登记" in alert[0][1].reason or "陌生" in alert[0][1].reason


def test_monitor_stays_quiet_for_owner(tmp_path):
    frames = [_frame(OBAMA)] * 60
    events = _run_monitor(tmp_path, frames, "never", timeout=1.5)
    assert not [e for e in events if e[0] == "alert"], f"主人不应触发告警：{events}"


def test_monitor_pause_stops_detection(tmp_path):
    cfg = Config(fps_limit=20.0, detect_interval=0.05, trigger_seconds=5.0)
    engine = FaceEngine(cfg, MODELS_DIR)
    owner = _owner_profile(engine)
    events: "queue.Queue[tuple]" = queue.Queue()
    fake = FakeCapture([_frame(MERKEL)] * 30)
    original = monitor_module.open_camera
    monitor_module.open_camera = lambda *a, **k: fake  # type: ignore[assignment]
    monitor = Monitor(cfg, engine, owner, events)
    try:
        monitor.start()
        time.sleep(0.5)
        monitor.pause(wait_release=True)
        time.sleep(0.3)
        drained = []
        while True:
            try:
                drained.append(events.get_nowait())
            except queue.Empty:
                break
        assert not [e for e in drained if e[0] == "alert"]
    finally:
        monitor.stop()
        monitor.join(timeout=3.0)
        monitor_module.open_camera = original  # type: ignore[assignment]

def test_snapshot_reports_owner_similarity(tmp_path):
    cfg = Config(fps_limit=20.0, detect_interval=0.05)
    engine = FaceEngine(cfg, MODELS_DIR)
    owner = _owner_profile(engine)
    events: "queue.Queue[tuple]" = queue.Queue()
    fake = FakeCapture([_frame(OBAMA)] * 40)
    original = monitor_module.open_camera
    monitor_module.open_camera = lambda *a, **k: fake  # type: ignore[assignment]
    monitor = Monitor(cfg, engine, owner, events)
    try:
        monitor.start()
        deadline = time.monotonic() + 4.0
        sim = -1.0
        while time.monotonic() < deadline:
            sim = monitor.snapshot().best_similarity
            if sim > 0.5:
                break
            time.sleep(0.05)
        snap = monitor.snapshot()
        assert snap.best_similarity > 0.5, f"应能测到主人相似度，实际 {snap.best_similarity}"
        assert snap.owner_present is True
    finally:
        monitor.stop()
        monitor.join(timeout=3.0)
        monitor_module.open_camera = original  # type: ignore[assignment]
