"""后台监控线程 + 判定状态机。

摄像头读取、检测、判定都在这个线程里完成；界面只通过事件队列接收结果，
避免 Tk 跨线程调用导致的随机崩溃。
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import cv2
import numpy as np

from .camera import open_camera
from .config import Config
from .detector import FaceEngine
from .owner import OwnerProfile
from .winutil import on_battery

log = logging.getLogger(__name__)


class PeekState:
    """把“当前是否有人偷窥”的瞬时信号变成稳定的告警/解除动作。"""

    IDLE = "idle"
    ALERT = "alert"
    COOLDOWN = "cooldown"

    def __init__(self, cfg: Config, clock: Callable[[], float] = time.monotonic):
        self.cfg = cfg
        self.clock = clock
        self.state = self.IDLE
        self._peek_since: float | None = None
        self._clear_since: float | None = None
        self._cooldown_until = 0.0

    def reset(self) -> None:
        self.state = self.IDLE
        self._peek_since = None
        self._clear_since = None
        self._cooldown_until = 0.0

    def update(self, peek: bool) -> str | None:
        """传入本帧是否偷窥，返回 'alert' / 'clear' / None。"""
        now = self.clock()
        if self.state == self.COOLDOWN:
            if now < self._cooldown_until:
                return None
            self.state = self.IDLE

        if self.state == self.IDLE:
            if not peek:
                self._peek_since = None
                return None
            if self._peek_since is None:
                self._peek_since = now
                log.debug("开始计时偷窥持续")
            if now - self._peek_since >= self.cfg.trigger_seconds:
                self.state = self.ALERT
                self._clear_since = None
                self._peek_since = None
                return "alert"
            return None

        # ALERT
        if peek:
            self._clear_since = None
            return None
        if self._clear_since is None:
            self._clear_since = now
        if self.cfg.auto_clear and now - self._clear_since >= self.cfg.clear_seconds:
            return self._leave_alert()
        return None

    def dismiss(self) -> bool:
        """手动解除：进入冷却期，期间不再触发。返回是否真的处于告警中。"""
        if self.state != self.ALERT:
            return False
        self._leave_alert()
        return True

    def _leave_alert(self) -> str:
        self.state = self.COOLDOWN
        self._cooldown_until = self.clock() + self.cfg.cooldown_seconds
        self._clear_since = None
        self._peek_since = None
        return "clear"


@dataclass
class MonitorSnapshot:
    paused: bool = False
    camera_ok: bool = False
    alert: bool = False
    faces: int = 0
    attending: int = 0
    owner_present: bool = False
    best_similarity: float = -1.0
    reason: str = "启动中"
    fps: float = 0.0
    low_power: bool = False
    on_battery: bool = False
    worker_threads: int = 0
    last_error: str = ""
    last_frame_jpeg: bytes | None = None
    history: list[str] = field(default_factory=list)


class Monitor(threading.Thread):
    """不停读取摄像头，把判定结果通过事件队列交给 UI 线程。"""

    def __init__(
        self,
        cfg: Config,
        engine: FaceEngine,
        owner: OwnerProfile | None,
        events: "queue.Queue[tuple]",
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__(name="privacy-monitor", daemon=True)
        self.cfg = cfg
        self.engine = engine
        self.owner = owner
        self.events = events
        self.state = PeekState(cfg, clock=clock)
        self.clock = clock
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._camera_released = threading.Event()
        self._camera_released.set()
        self._snapshot = MonitorSnapshot()
        self._lock = threading.Lock()
        self._cap: cv2.VideoCapture | None = None
        self._camera_error_streak = 0
        self._paused_emitted: bool | None = None
        self._last_preview_at = 0.0
        self._idle_streak = 0
        self._on_battery = False
        self._power_checked_at = 0.0

    # ------------------------------------------------------------------ 控制
    def stop(self) -> None:
        self._stop.set()
        self._paused.clear()

    def pause(self, wait_release: bool = False, timeout: float = 6.0) -> None:
        self._paused.set()
        # 暂停期间不保留告警计时，恢复后重新累计
        self.state.reset()
        if wait_release:
            self._camera_released.wait(timeout)
        log.info("监控已暂停")

    def resume(self) -> None:
        self.state.reset()
        self._paused.clear()
        self._paused_emitted = None
        log.info("监控已恢复")

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    def dismiss(self) -> bool:
        return self.state.dismiss()

    def snapshot(self) -> MonitorSnapshot:
        with self._lock:
            snap = MonitorSnapshot(**{k: v for k, v in self._snapshot.__dict__.items()})
            snap.history = list(self._snapshot.history[-8:])
            return snap

    # ------------------------------------------------------------------ 主循环
    def run(self) -> None:
        log.info("监控线程启动")
        last_analysis = 0.0
        frame_interval = 1.0 / max(1.0, self.cfg.fps_limit)
        fps_window_start = self.clock()
        frames = 0
        # 空闲降频：连续多次“画面无变化且无告警”后，降低检测频率与采集帧率
        idle_streak = 0
        idle_from = max(4, int(round(2.0 / max(0.02, self.cfg.detect_interval))))
        idle_detect_interval = max(self.cfg.detect_interval, 1.0 / max(0.5, self.cfg.idle_fps_limit))
        idle_frame_interval = max(frame_interval, 1.0 / max(0.5, self.cfg.idle_fps_limit))

        while not self._stop.is_set():
            if self._paused.is_set():
                self._release_camera()
                if self._paused_emitted is not True:
                    self._paused_emitted = True
                    self._emit("paused", True)
                time.sleep(0.1)
                continue

            if self._cap is None:
                if not self._open_camera():
                    time.sleep(3.0)
                    continue

            ok, frame = self._cap.read()
            if not ok or frame is None or frame.size == 0:
                self._on_camera_lost("读取帧失败")
                time.sleep(0.5)
                continue

            now = self.clock()
            frames += 1
            if now - fps_window_start >= 1.0:
                fps = frames / (now - fps_window_start)
                frames = 0
                fps_window_start = now
                with self._lock:
                    self._snapshot.fps = round(fps, 1)

            low_power = self._low_power_enabled(now)
            if low_power and idle_streak >= idle_from:
                detect_interval = idle_detect_interval
                cur_frame_interval = idle_frame_interval
            else:
                detect_interval = self.cfg.detect_interval
                cur_frame_interval = frame_interval

            if now - last_analysis >= detect_interval:
                last_analysis = now
                idle_streak = self._analyze_frame(frame, now)
            with self._lock:
                self._snapshot.low_power = low_power and idle_streak >= idle_from
                self._snapshot.on_battery = self._on_battery
                self._snapshot.worker_threads = threading.active_count()

            elapsed = self.clock() - now
            time.sleep(max(0.0, cur_frame_interval - elapsed))

        self._release_camera()
        log.info("监控线程退出")

    def _low_power_enabled(self, now: float) -> bool:
        """是否允许自动降频。电池模式下更积极。"""
        self._refresh_power_state(now)
        if not self.cfg.low_power_mode:
            return False
        if self.cfg.power_save_on_battery and self._on_battery:
            return True
        return True

    def _refresh_power_state(self, now: float) -> None:
        if now - self._power_checked_at < 5.0:
            return
        self._power_checked_at = now
        try:
            self._on_battery = bool(on_battery())
        except Exception:
            self._on_battery = False

    # ------------------------------------------------------------------
    def _analyze_frame(self, frame: np.ndarray, now: float) -> int:
        """分析一帧，返回“空闲计数”：0 表示有变化或告警，否则累加。"""
        try:
            analysis = self.engine.analyze(frame, self.owner, self.cfg.owner_threshold)
        except Exception:
            log.exception("分析画面出错")
            self._emit("error", "分析画面出错，详见日志")
            time.sleep(0.2)
            return 0

        action = self.state.update(analysis.peek)
        similarities = [f.similarity for f in analysis.faces if f.similarity is not None]
        best_similarity = max(similarities) if similarities else -1.0

        jpeg = None
        with self._lock:
            if self.cfg.show_preview and (
                now - self._last_preview_at >= 1.0 / max(1.0, self.cfg.preview_fps)
            ):
                self._last_preview_at = now
                ok, buf = cv2.imencode(".jpg", self.engine.draw_debug(frame, analysis), [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ok:
                    jpeg = buf.tobytes()
            self._snapshot.faces = analysis.face_count
            self._snapshot.attending = analysis.attending
            self._snapshot.owner_present = analysis.owner_present
            self._snapshot.best_similarity = round(float(best_similarity), 3)
            self._snapshot.reason = analysis.reason
            self._snapshot.last_frame_jpeg = jpeg or self._snapshot.last_frame_jpeg
            if action == "alert":
                self._snapshot.alert = True
            elif action == "clear":
                self._snapshot.alert = False

        if action == "alert":
            log.warning("检测到偷窥：%s", analysis.reason)
            with self._lock:
                self._snapshot.history.append(analysis.reason)
            self._emit("alert", analysis)
            return 0
        if action == "clear":
            log.info("偷窥告警解除：%s", analysis.reason)
            self._emit("clear", analysis.reason)
            return 0

        self._emit("analysis", analysis)
        # 静止画面（无脸且没有正对屏幕的人）累计空闲计数，用于降频
        if analysis.face_count == 0:
            return self._idle_streak + 1
        return 0

    def _open_camera(self) -> bool:
        index = int(self.cfg.camera_index)
        cap = open_camera(index, self.cfg.frame_width, self.cfg.frame_height, self.cfg.fps_limit)
        if cap is None:
            self._camera_error_streak += 1
            message = f"无法打开摄像头 {index}（第 {self._camera_error_streak} 次重试）"
            if self._camera_error_streak in (1, 5) or self._camera_error_streak % 20 == 0:
                log.error(message)
                self._emit("camera", False, message)
            with self._lock:
                self._snapshot.camera_ok = False
                self._snapshot.last_error = message
            return False

        self._cap = cap
        self._camera_released.clear()
        self._camera_error_streak = 0
        log.info("摄像头 %s 已就绪", index)
        self._emit("camera", True, "摄像头已就绪")
        with self._lock:
            self._snapshot.camera_ok = True
            self._snapshot.last_error = ""
        return True

    def _release_camera(self) -> None:
        cap, self._cap = self._cap, None
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
            log.info("摄像头已释放")
        self._camera_released.set()

    def _on_camera_lost(self, reason: str) -> None:
        self._release_camera()
        self._camera_error_streak += 1
        if self._camera_error_streak in (1, 5) or self._camera_error_streak % 20 == 0:
            message = f"{reason}，正在重新连接摄像头"
            log.warning(message)
            self._emit("camera", False, message)
        with self._lock:
            self._snapshot.camera_ok = False
            self._snapshot.last_error = reason

    def _emit(self, kind: str, *payload) -> None:
        try:
            self.events.put_nowait((kind, *payload))
        except queue.Full:
            log.debug("UI 事件队列已满，丢弃事件 %s", kind)


