"""程序主控：把监控线程、遮罩、托盘、热键、登记窗口串起来。

线程约定：
- Tk 主线程：所有窗口操作、配置保存、状态更新；
- Monitor 线程：摄像头 + 检测，只通过 events 队列向外发消息；
- 托盘/热键线程：只通过 commands 队列发命令。
"""

from __future__ import annotations

import io
import logging
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from typing import Any

from PIL import Image, ImageTk

from .config import Config
from .detector import Analysis, FaceEngine
from .enroll import EnrollmentWindow
from .calibrate import CalibrationWindow
from .hotkeys import Hotkeys
from .monitor import Monitor
from .overlay import ALERT_TITLE, BlurOverlay, Toast
from .owner import OwnerProfile
from .paths import ASSETS_DIR, CONFIG_PATH, LOG_PATH, MODELS_DIR, PROFILE_PATH
from .security import has_pin
from .settings import PinDialog, SettingsWindow
from .tray import TrayIcon
from .verify import RESULT_OWNER, RESULT_PIN, OwnerVerifyDialog
from .winutil import message_beep, open_path, set_startup, startup_enabled

log = logging.getLogger(__name__)


class PreviewWindow:
    """可选的实时预览窗（默认关闭），用于确认检测是否正常。"""

    W, H = 720, 540

    def __init__(self, root: tk.Tk, on_closed):
        self.root = root
        self.on_closed = on_closed
        self.win = tk.Toplevel(root)
        self.win.title("Privacy Guard · 监控预览")
        self.win.geometry(f"{self.W}x{self.H + 40}")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.label = tk.Label(self.win, bg="#101014")
        self.label.pack(fill="both", expand=True)
        self.info = tk.Label(self.win, text="等待画面…", anchor="w", font=("Microsoft YaHei UI", 10))
        self.info.pack(fill="x", padx=8, pady=4)
        self._photo: ImageTk.PhotoImage | None = None

    def update(self, jpeg: bytes, text: str = "") -> None:
        try:
            image = Image.open(io.BytesIO(jpeg)).convert("RGB")
            photo = ImageTk.PhotoImage(image)
        except Exception:
            log.debug("预览画面解码失败", exc_info=True)
            return
        self.label.configure(image=photo)
        self._photo = photo
        if text:
            self.info.configure(text=text)

    def close(self) -> None:
        try:
            self.win.destroy()
        except Exception:
            pass
        self.on_closed()


class App:
    def __init__(
        self,
        cfg: Config,
        config_path: Path = CONFIG_PATH,
        suppress_enrollment: bool = False,
        simulate_alert: bool = False,
        calibrate: bool = False,
    ):
        self.cfg = cfg
        self.config_path = pathlib_path(config_path)
        self.suppress_enrollment = suppress_enrollment
        self.simulate_alert = simulate_alert
        self.calibrate = calibrate
        self.root = tk.Tk()
        self.root.title("Privacy Guard")
        self.root.withdraw()
        try:
            icon = ASSETS_DIR / "privacy_guard_round.ico"
            if icon.exists():
                self.root.iconbitmap(default=str(icon))
        except Exception:
            log.debug("设置窗口图标失败", exc_info=True)

        self.events: "queue.Queue[tuple[Any, ...]]" = queue.Queue(maxsize=400)
        self.commands: "queue.Queue[str]" = queue.Queue(maxsize=100)

        self.owner = OwnerProfile.load(PROFILE_PATH)
        self.engine = FaceEngine(cfg, MODELS_DIR)
        self.monitor = Monitor(cfg, self.engine, self.owner, self.events)
        self.overlay = BlurOverlay(self.root, cfg, self._dismiss_from_overlay)
        self.toast = Toast(self.root)
        self.tray = TrayIcon(self.commands, self._tray_status)
        self.hotkeys = Hotkeys()

        self.enroll: EnrollmentWindow | None = None
        self.settings: SettingsWindow | None = None
        self.calibration: CalibrationWindow | None = None
        self.preview: PreviewWindow | None = None
        self._quitting = False
        self._last_preview_update = 0.0
        self._last_camera_toast = 0.0
        self._last_status_refresh = 0.0
        self._alert_shown = False
        self._last_trim = 0.0
        self._last_mem = 0.0

    # ------------------------------------------------------------------ 启动
    def run(self) -> None:
        self.root.after(50, self._start)
        self.root.after(100, self._pump)
        try:
            self.root.mainloop()
        finally:
            self._shutdown()

    def _start(self) -> None:
        log.info("Privacy Guard 启动（主人档案：%s）", "已登记" if self.owner else "未登记")
        self.tray.start()
        self.hotkeys.start(
            {
                self.cfg.hotkey_toggle: lambda: self._post("toggle"),
                self.cfg.hotkey_dismiss: lambda: self._post("dismiss"),
            }
        )
        self.monitor.start()
        if self.cfg.show_preview:
            self._open_preview()
        if self.owner is None and not self.suppress_enrollment:
            self.root.after(1200, self._first_run_hint)
        if self.simulate_alert:
            self.root.after(1500, self._simulate_alert)
            self.root.after(7000, self._simulate_dismiss)
        if self.calibrate:
            self.root.after(1200, self._open_calibration)

    def _simulate_alert(self) -> None:
        """预览用：不依赖摄像头，直接弹一次告警，方便确认视觉效果。"""
        analysis = Analysis(peek=True, reason="模拟告警：检测到有人偷窥屏幕（演示）")
        try:
            self.events.put_nowait(("alert", analysis))
        except queue.Full:
            pass

    def _simulate_dismiss(self) -> None:
        # 演示用：不经过密码校验，直接撤掉
        self.overlay.hide()
        self._alert_shown = False
        self._refresh_tray_state()

    def _first_run_hint(self) -> None:
        if self.owner is None and not self._quitting:
            self.toast.show("首次使用：请先登记主人面部", 6)
            self.open_enrollment()

    def _post(self, command: str) -> None:
        try:
            self.commands.put_nowait(command)
        except queue.Full:
            pass

    # ------------------------------------------------------------------ 轮询
    def _pump(self) -> None:
        if self._quitting:
            return
        self._drain_commands()
        self._drain_events()
        now = time.monotonic()
        if now - self._last_status_refresh >= 2.0:
            self._last_status_refresh = now
            self._refresh_tray_state()
        # 定期把闲置内存还给系统，避免和 ComfyUI 等大程序抢物理内存
        if now - self._last_trim >= 60.0:
            self._last_trim = now
            self._trim_memory()
        self.root.after(120, self._pump)

    def _trim_memory(self) -> None:
        try:
            from .winutil import process_private_mb, trim_working_set

            before = process_private_mb()
            trim_working_set()
            self._last_mem = before
            log.debug("内存整理：%s MB -> %s MB", before, process_private_mb())
        except Exception:
            pass

    def _drain_commands(self) -> None:
        while True:
            try:
                command = self.commands.get_nowait()
            except queue.Empty:
                return
            try:
                self._handle_command(command)
            except Exception:
                log.exception("处理命令 %s 失败", command)

    def _handle_command(self, command: str) -> None:
        if command == "toggle":
            if self.monitor.paused:
                self._resume_monitor()
            else:
                self._pause_monitor()
        elif command == "pause":
            self._pause_monitor()
        elif command == "resume":
            self._resume_monitor()
        elif command == "dismiss":
            self._dismiss(manual=True)
        elif command == "enroll":
            self.open_enrollment()
        elif command == "calibrate":
            self._open_calibration()
        elif command == "settings":
            self._open_settings()
        elif command == "preview":
            self._open_preview()
        elif command == "open_config":
            self.cfg.save(self.config_path)
            open_path(self.config_path)
        elif command == "open_log":
            open_path(LOG_PATH if LOG_PATH.exists() else LOG_PATH.parent)
        elif command == "toggle_startup":
            enabled = not self.cfg.startup
            if set_startup(enabled):
                self.cfg.startup = enabled
                self.cfg.save(self.config_path)
                self.toast.show("已开启开机自启" if enabled else "已关闭开机自启")
            else:
                self.toast.show("设置开机自启失败，请查看日志")
        elif command == "quit":
            self.quit()

    def _drain_events(self) -> None:
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            try:
                if kind == "alert":
                    self._on_alert(event[1])
                elif kind == "clear":
                    self._on_clear(event[1] if len(event) > 1 else "")
                elif kind == "camera":
                    self._on_camera(event[1], event[2])
                elif kind == "paused":
                    self._refresh_tray_state()
                elif kind == "analysis":
                    self._on_analysis(event[1])
                elif kind == "error":
                    self.toast.show(str(event[1]))
            except Exception:
                log.exception("处理事件 %s 失败", kind)

    # ------------------------------------------------------------------ 事件
    def _on_alert(self, analysis: Analysis) -> None:
        if self._quitting:
            return
        self._alert_shown = True
        reason = analysis.reason
        if self.cfg.overlay_enabled:
            try:
                self.overlay.show(reason)
            except Exception:
                log.exception("显示遮挡失败")
        self.toast.show(ALERT_TITLE, self.cfg.toast_seconds)
        if self.cfg.sound:
            threading.Thread(target=message_beep, daemon=True).start()
        if self.cfg.tray_balloon:
            self.tray.notify(f"{ALERT_TITLE}：{reason}")
        self.tray.set_state("alert")
        log.warning("告警：%s", reason)

    def _on_clear(self, reason: str) -> None:
        self._alert_shown = False
        self.overlay.hide()
        self.tray.set_state("idle")
        if reason:
            log.info("画面恢复安全：%s", reason)

    def _on_camera(self, ok: bool, message: str) -> None:
        if ok:
            self.tray.set_state("paused" if self.monitor.paused else "idle")
            return
        now = time.monotonic()
        if now - self._last_camera_toast > 60:
            self._last_camera_toast = now
            self.toast.show(message, 4)
        self.tray.set_state("paused")

    def _on_analysis(self, analysis: Analysis) -> None:
        if self.preview is None:
            return
        now = time.monotonic()
        if now - self._last_preview_update < 0.12:
            return
        snap = self.monitor.snapshot()
        if snap.last_frame_jpeg:
            self._last_preview_update = now
            text = f"{analysis.reason} · 正对屏幕 {analysis.attending}/{analysis.face_count} 张脸 · {snap.fps:.1f} fps"
            self.preview.update(snap.last_frame_jpeg, text)

    # ------------------------------------------------------------------ 动作
    def _pause_monitor(self) -> None:
        if self.monitor.paused:
            return
        self.monitor.pause()
        self.overlay.hide()
        self._alert_shown = False
        self.tray.set_state("paused")
        self.toast.show("监控已暂停（摄像头已关闭）")

    def _resume_monitor(self) -> None:
        if not self.monitor.paused and self.monitor.is_alive():
            return
        self.monitor.resume()
        self.tray.set_state("idle")
        self.toast.show("监控已恢复")

    def _dismiss_from_overlay(self) -> None:
        self._dismiss(manual=True)

    def _dismiss(self, manual: bool = False) -> None:
        if manual and (self.overlay.visible or self._alert_shown):
            # 1) 要求主人本人：先做人脸验证（可选密码兜底）
            if self.cfg.dismiss_requires_owner and self.owner is not None and self.owner.count > 0:
                choice = OwnerVerifyDialog.ask(
                    self.root,
                    self.cfg,
                    lambda: self.monitor.snapshot().best_similarity,
                    allow_pin=has_pin(self.cfg),
                )
                if choice == RESULT_PIN:
                    if not PinDialog.ask(self.root, self.cfg):
                        return
                elif choice != RESULT_OWNER:
                    self.toast.show("主人验证未通过，遮罩保持")
                    return
            # 2) 只设了密码
            elif has_pin(self.cfg):
                if not PinDialog.ask(self.root, self.cfg):
                    return
        self.overlay.hide()
        if manual:
            dismissed = self.monitor.dismiss()
            self._alert_shown = False
            if dismissed:
                self.toast.show(f"已解除遮挡，{int(self.cfg.cooldown_seconds)} 秒内不再提醒")
        self._refresh_tray_state()

    # ------------------------------------------------------------------ 登记
    def open_enrollment(self) -> None:
        if self.enroll is not None:
            self.enroll.win.lift()
            return
        if self._quitting:
            return
        self.overlay.hide()
        self.monitor.pause(wait_release=True)
        try:
            engine = FaceEngine(self.cfg, MODELS_DIR)
            self.enroll = EnrollmentWindow(
                self.root,
                self.cfg,
                engine,
                on_saved=self._on_owner_saved,
                on_closed=self._on_enroll_closed,
            )
        except Exception:
            log.exception("打开登记窗口失败")
            self.monitor.resume()
            self.toast.show("打开登记窗口失败，详见日志")

    def _on_owner_saved(self, profile: OwnerProfile) -> None:
        self.owner = profile
        self.monitor.owner = profile
        self.toast.show(f"主人档案已保存（{profile.count} 个样本）")
        log.info("主人档案已更新：%d 个样本", profile.count)

    def _on_enroll_closed(self) -> None:
        self.enroll = None
        if not self._quitting:
            self.monitor.resume()
            if self.owner is None:
                self.toast.show("尚未登记主人：只有画面中出现两人及以上才会提醒", 5)

    # ------------------------------------------------------------------ 校准
    def _open_calibration(self) -> None:
        if self.calibration is not None:
            try:
                if self.calibration.win.winfo_exists():
                    self.calibration.win.lift()
                    return
            except Exception:
                pass
            self.calibration = None
        if self._quitting:
            return
        self.overlay.hide()
        self.monitor.pause(wait_release=True)
        try:
            engine = FaceEngine(self.cfg, MODELS_DIR)
            self.calibration = CalibrationWindow(
                self.root,
                self.cfg,
                engine,
                self.owner,
                on_profile_saved=self._on_owner_saved,
                on_closed=self._on_calibration_closed,
                config_path=self.config_path,
            )
        except Exception:
            log.exception("打开校准窗口失败")
            self.calibration = None
            self.monitor.resume()
            self.toast.show("打开校准窗口失败，详见日志")

    def _on_calibration_closed(self) -> None:
        self.calibration = None
        if not self._quitting:
            self.monitor.resume()

    # ------------------------------------------------------------------ 设置
    def _open_settings(self) -> None:
        if self.settings is not None:
            try:
                if self.settings.win.winfo_exists():
                    self.settings.win.lift()
                    self.settings.win.focus_force()
                    return
            except Exception:
                pass
            self.settings = None
        if self._quitting:
            return
        try:
            self.settings = SettingsWindow(
                self.root, self.cfg, self.config_path, on_saved=self._on_settings_saved
            )
        except Exception:
            log.exception("打开设置窗口失败")
            self.settings = None
            self.toast.show("打开设置窗口失败，详见日志")

    def _on_settings_saved(self) -> None:
        self.settings = None
        # 线程数与检测尺寸可热应用（OpenCV 线程数是全局设置）
        try:
            limits = self.cfg.apply_runtime_limits()
            log.info("已应用新的资源限制：OpenCV 线程 %s", limits["opencv_threads"])
        except Exception:
            log.warning("应用资源限制失败", exc_info=True)
        self.toast.show("设置已保存")
        if not self.cfg.overlay_enabled and self.overlay.visible:
            self.overlay.hide()
            self._alert_shown = False
        self._refresh_tray_state()
        safe = {
            key: value
            for key, value in self.cfg.as_dict().items()
            if not key.startswith("dismiss_pin")
        }
        log.info("设置已更新：%s", safe)

    # ------------------------------------------------------------------ 预览
    def _open_preview(self) -> None:
        if self.preview is not None:
            self.preview.win.lift()
            return
        self.cfg.show_preview = True
        self.preview = PreviewWindow(self.root, on_closed=self._on_preview_closed)

    def _on_preview_closed(self) -> None:
        self.preview = None
        self.cfg.show_preview = False

    # ------------------------------------------------------------------ 托盘
    def _tray_status(self) -> str:
        if self.overlay.visible:
            return "正在遮挡 · 检测到偷窥"
        if self.monitor.paused:
            return "已暂停"
        snap = self.monitor.snapshot()
        if not snap.camera_ok:
            return "摄像头未就绪"
        suffix = " · 省电" if snap.low_power else ""
        return f"监控中 · 画面 {snap.faces} 张脸{suffix}"

    def _refresh_tray_state(self) -> None:
        if self.overlay.visible:
            state = "alert"
        elif self.monitor.paused:
            state = "paused"
        else:
            state = "idle"
        self.tray.set_state(state)

    # ------------------------------------------------------------------ 退出
    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        log.info("正在退出…")
        try:
            self.monitor.stop()
            self.monitor.join(timeout=2.0)
        except Exception:
            log.debug("停止监控线程失败", exc_info=True)
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        try:
            self.overlay.hide()
        except Exception:
            pass
        try:
            self.cfg.show_preview = self.preview is not None
            self.cfg.save(self.config_path)
        except Exception:
            log.debug("退出时保存配置失败", exc_info=True)
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def _shutdown(self) -> None:
        if not self._quitting:
            self.quit()


def pathlib_path(value: Any) -> Path:
    return value if isinstance(value, Path) else Path(value)


def bootstrap_startup_flag(cfg: Config) -> None:
    """配置说开自启、注册表里却没有（例如重装/移动目录），补写一次。"""
    if cfg.startup and not startup_enabled():
        if set_startup(True):
            log.info("已按配置同步开机自启项")

