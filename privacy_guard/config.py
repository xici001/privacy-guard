"""配置读写。

配置文件是项目目录下的 config.json；字段缺失时用默认值补齐，
不会因为手工删掉某一行就崩溃。保存使用「临时文件 + 替换」避免写坏。
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from .paths import CONFIG_PATH

log = logging.getLogger(__name__)


@dataclass
class Config:
    # ---- 摄像头 / 检测 ----
    camera_index: int = 0
    frame_width: int = 640
    frame_height: int = 480
    fps_limit: float = 12.0
    detect_interval: float = 0.12
    face_score: float = 0.75          # YuNet 置信度下限
    min_face_px: int = 70             # 人脸最小宽度（原图坐标，640 宽画面下约 1.5 米内）
    attending_yaw: float = 0.35       # 鼻尖偏移 / 眼距，小于该值视为正对屏幕
    # ---- 判定 ----
    trigger_seconds: float = 0.4      # 持续多久算“有人偷窥”
    clear_seconds: float = 2.5        # 画面恢复安全多久后自动解除
    cooldown_seconds: float = 5.0     # 手动解除后的静默期
    auto_clear: bool = True
    owner_threshold: float = 0.40     # SFace 余弦相似度阈值（>= 判为主人）
    alert_without_owner: bool = False # 未登记主人时，单人也报警（不推荐）
    # ---- 遮罩 ----
    overlay_enabled: bool = True
    overlay_dim: float = 0.45         # 变暗比例 0~0.9
    overlay_blur_scale: float = 0.12  # 缩放到原图的 12% 再高斯模糊，等效强模糊
    overlay_refresh_seconds: float = 0.0  # >0 时定期重新截屏（会有一瞬闪烁）
    overlay_show_hint: bool = True
    # ---- 提示 ----
    toast_seconds: float = 3.5
    sound: bool = True
    tray_balloon: bool = True
    # ---- 系统 ----
    startup: bool = False
    # ---- 资源占用（与 ComfyUI / 大模型共存）----
    cpu_threads: int = 2             # OpenCV 运算线程数，越小越不抢 CPU；0 = 自动
    low_power_mode: bool = True      # 自动空闲降频：画面稳定时降低检测频率
    idle_fps_limit: float = 2.0      # 空闲（无变化）时的摄像头帧率
    power_save_on_battery: bool = True  # 使用电池时进一步降频
    detector_input_px: int = 320     # 送入人脸检测的短边尺寸（越小越省，320 足够）
    preview_fps: float = 5.0         # 预览画面刷新上限
    dismiss_requires_owner: bool = False  # 解除遮挡时必须先通过人脸验证
    dismiss_pin_hash: str = ""   # 解除遮挡密码（加盐 SHA-256，空 = 不启用）
    dismiss_pin_salt: str = ""
    hotkey_toggle: str = "<ctrl>+<alt>+p"
    hotkey_dismiss: str = "<ctrl>+<alt>+u"
    log_level: str = "INFO"
    show_preview: bool = False

    # ------------------------------------------------------------------
    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = Path(path or CONFIG_PATH)
        data: dict[str, Any] = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data = raw
                else:
                    log.warning("%s 内容不是 JSON 对象，使用默认配置", path)
            except Exception:
                log.exception("读取 %s 失败，使用默认配置", path)
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            log.info("配置中有未知字段（忽略）：%s", ", ".join(unknown))
        cfg = cls(**{k: v for k, v in data.items() if k in known})
        cfg.validate()
        return cfg

    def save(self, path: Path | None = None) -> None:
        path = Path(path or CONFIG_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {f.name: getattr(self, f.name) for f in fields(self)}
        fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    # ------------------------------------------------------------------
    def validate(self) -> None:
        """把明显越界的值拉回合理范围，避免程序因手改配置而失控。"""

        def clamp(name: str, lo: float, hi: float) -> None:
            value = getattr(self, name)
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = lo
            new = min(hi, max(lo, value))
            if new != getattr(self, name):
                log.warning("配置项 %s=%r 越界，已改为 %r", name, getattr(self, name), new)
                setattr(self, name, new)

        clamp("fps_limit", 1.0, 30.0)
        clamp("detect_interval", 0.03, 2.0)
        clamp("face_score", 0.3, 0.99)
        clamp("attending_yaw", 0.1, 0.9)
        clamp("trigger_seconds", 0.0, 10.0)
        clamp("clear_seconds", 0.0, 60.0)
        clamp("cooldown_seconds", 0.0, 600.0)
        clamp("owner_threshold", 0.1, 0.9)
        clamp("overlay_dim", 0.0, 0.9)
        clamp("overlay_blur_scale", 0.02, 0.5)
        clamp("overlay_refresh_seconds", 0.0, 30.0)
        clamp("toast_seconds", 0.5, 30.0)
        clamp("idle_fps_limit", 0.5, 10.0)
        clamp("preview_fps", 1.0, 30.0)
        if self.cpu_threads < 0:
            self.cpu_threads = 0
        if self.cpu_threads > 8:
            self.cpu_threads = 8
        if self.detector_input_px < 160:
            self.detector_input_px = 160
        if self.detector_input_px > 960:
            self.detector_input_px = 960
        if self.camera_index < 0:
            self.camera_index = 0
        if self.min_face_px < 30:
            self.min_face_px = 30
        if self.frame_width < 320:
            self.frame_width = 320
        if self.frame_height < 240:
            self.frame_height = 240
        self.log_level = str(self.log_level).upper()
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            self.log_level = "INFO"
        # 密码哈希与盐必须成对出现，否则视为未设置
        self.dismiss_pin_hash = str(self.dismiss_pin_hash or "").strip()
        self.dismiss_pin_salt = str(self.dismiss_pin_salt or "").strip()
        if bool(self.dismiss_pin_hash) != bool(self.dismiss_pin_salt):
            log.warning("解除密码数据不完整，已清除")
            self.dismiss_pin_hash = ""
            self.dismiss_pin_salt = ""
        if self.dismiss_pin_hash and len(self.dismiss_pin_hash) != 64:
            log.warning("解除密码哈希格式异常，已清除")
            self.dismiss_pin_hash = ""
            self.dismiss_pin_salt = ""
        if self.hotkey_toggle and not self.hotkey_toggle.startswith("<"):
            log.warning("hotkey_toggle 需形如 <ctrl>+<alt>+p，已回退默认值")
            self.hotkey_toggle = "<ctrl>+<alt>+p"
        if self.hotkey_dismiss and not self.hotkey_dismiss.startswith("<"):
            log.warning("hotkey_dismiss 需形如 <ctrl>+<alt>+u，已回退默认值")
            self.hotkey_dismiss = "<ctrl>+<alt>+u"

    def as_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    # ------------------------------------------------------------------
    def apply_runtime_limits(self) -> dict[str, Any]:
        """把“资源占用”相关配置真正作用到当前进程。

        - OpenCV 默认会按 CPU 核数开满线程（本机 24 核就会开 24 个），
          在后台常驻程序里会和 ComfyUI / 大模型推理抢核心，这里限制到 1~3 个；
        - OpenMP 的等待线程同样会空转占核，一并限制。
        返回实际生效的线程数，便于日志记录。
        """
        import cv2
        import os

        cores = os.cpu_count() or 4
        threads = int(self.cpu_threads) if self.cpu_threads > 0 else max(1, cores // 4)
        threads = max(1, min(threads, 4))
        try:
            cv2.setNumThreads(threads)
        except Exception:
            pass
        for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            os.environ[key] = str(threads)
        return {"python_cores": cores, "opencv_threads": threads}
