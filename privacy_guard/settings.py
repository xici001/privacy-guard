"""设置窗口与解除密码对话框。"""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Callable

from .config import Config
from .security import PIN_MAX_LEN, PIN_MIN_LEN, clear_pin, has_pin, set_pin, valid_pin_format, verify_pin
from .winutil import primary_screen, set_startup

log = logging.getLogger(__name__)


class PinDialog:
    """要求输入解除密码；未设置密码时直接放行。"""

    @staticmethod
    def ask(root: tk.Tk, cfg: Config, attempts: int = 3) -> bool:
        if not has_pin(cfg):
            return True

        win = tk.Toplevel(root)
        win.title("Privacy Guard · 解除遮挡")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        pw, _ph = primary_screen()
        width, height = 380, 190
        win.geometry(f"{width}x{height}+{max(0, (pw - width) // 2)}+220")

        result = {"ok": False}
        left = {"n": attempts}

        ttk.Label(win, text="输入解除密码", font=("Microsoft YaHei UI", 13, "bold")).pack(pady=(18, 2))
        ttk.Label(win, text="有人偷看时，遮罩需要密码才能解除", foreground="#777777").pack()
        var = tk.StringVar()
        entry = ttk.Entry(win, textvariable=var, show="*", justify="center", font=("Consolas", 16))
        entry.pack(fill="x", padx=36, pady=10)
        message = ttk.Label(win, text="", foreground="#c0392b")
        message.pack()

        def submit() -> None:
            if verify_pin(cfg, var.get()):
                result["ok"] = True
                win.destroy()
                return
            left["n"] -= 1
            if left["n"] <= 0:
                win.destroy()
                return
            message.configure(text=f"密码错误，还可尝试 {left['n']} 次")
            var.set("")

        row = ttk.Frame(win)
        row.pack(pady=(4, 0))
        ttk.Button(row, text="解除", command=submit, width=10).pack(side="left", padx=6)
        ttk.Button(row, text="取消", command=win.destroy, width=10).pack(side="left", padx=6)

        win.bind("<Return>", lambda _e: submit())
        win.bind("<Escape>", lambda _e: win.destroy())
        try:
            win.grab_set()
        except tk.TclError:
            pass
        entry.focus_force()
        win.wait_window()
        return result["ok"]


class SettingsWindow:
    """图形化修改 config.json，避免手工编辑 JSON。"""

    def __init__(self, root: tk.Tk, cfg: Config, config_path, on_saved: Callable[[], None]):
        self.root = root
        self.cfg = cfg
        self.config_path = config_path
        self.on_saved = on_saved
        self.win = tk.Toplevel(root)
        self.win.title("Privacy Guard · 设置")
        self.win.resizable(False, False)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._center()

    # ------------------------------------------------------------------
    def _center(self) -> None:
        pw, ph = primary_screen()
        self.win.update_idletasks()
        w = max(640, self.win.winfo_reqwidth())
        h = max(560, self.win.winfo_reqheight())
        self.win.geometry(f"{w}x{h}+{max(0, (pw - w) // 2)}+{max(0, (ph - h) // 2 - 40)}")

    def _build(self) -> None:
        notebook = ttk.Notebook(self.win)
        notebook.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        self._build_detection(notebook)
        self._build_overlay(notebook)
        self._build_system(notebook)

        footer = ttk.Frame(self.win)
        footer.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(footer, text="恢复默认", command=self._restore_defaults, width=10).pack(side="left")
        ttk.Button(footer, text="保存并应用", command=self._save, width=12).pack(side="right")
        ttk.Button(footer, text="取消", command=self.close, width=10).pack(side="right", padx=8)

    # ------------------------------------------------------------------
    def _tab(self, notebook: ttk.Notebook, title: str) -> ttk.Frame:
        frame = ttk.Frame(notebook, padding=12)
        notebook.add(frame, text=title)
        frame.columnconfigure(1, weight=1)
        return frame

    def _scale_row(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        var: tk.DoubleVar,
        lo: float,
        hi: float,
        fmt: str,
        hint: str | None = None,
    ) -> int:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=(8, 0))
        ttk.Scale(parent, from_=lo, to=hi, variable=var, orient="horizontal", length=330).grid(
            row=row, column=1, sticky="w", padx=8, pady=(8, 0)
        )
        value = ttk.Label(parent, width=7, anchor="e")
        value.grid(row=row, column=2, sticky="e", pady=(8, 0))

        def refresh(*_args) -> None:
            value.configure(text=fmt.format(var.get()))

        var.trace_add("write", refresh)
        refresh()
        row += 1
        if hint:
            ttk.Label(parent, text=hint, foreground="#8a8a8a").grid(
                row=row, column=0, columnspan=3, sticky="w", padx=2
            )
            row += 1
        return row

    def _build_detection(self, notebook: ttk.Notebook) -> None:
        frame = self._tab(notebook, "检测")
        cfg = self.cfg
        self.owner_threshold = tk.DoubleVar(value=cfg.owner_threshold)
        self.trigger_seconds = tk.DoubleVar(value=cfg.trigger_seconds)
        self.clear_seconds = tk.DoubleVar(value=cfg.clear_seconds)
        self.cooldown_seconds = tk.DoubleVar(value=cfg.cooldown_seconds)
        self.min_face_px = tk.DoubleVar(value=cfg.min_face_px)
        self.face_score = tk.DoubleVar(value=cfg.face_score)

        row = 0
        row = self._scale_row(frame, row, "主人相似度阈值", self.owner_threshold, 0.20, 0.70, "{:.2f}",
                              "越高越严格；总被误判成陌生人时调低到 0.35 左右")
        row = self._scale_row(frame, row, "触发时长（秒）", self.trigger_seconds, 0.0, 3.0, "{:.2f}",
                              "陌生人持续多久才弹出遮罩")
        row = self._scale_row(frame, row, "自动解除（秒）", self.clear_seconds, 0.0, 10.0, "{:.1f}",
                              "画面恢复安全多久后自动撤掉遮罩")
        row = self._scale_row(frame, row, "手动解除冷却（秒）", self.cooldown_seconds, 0.0, 30.0, "{:.1f}",
                              "解除后这段时间内不再重复提醒")
        row = self._scale_row(frame, row, "最小人脸尺寸（px）", self.min_face_px, 40, 200, "{:.0f}",
                              "小于该宽度的脸忽略，用来过滤远处路人")
        row = self._scale_row(frame, row, "人脸置信度下限", self.face_score, 0.50, 0.95, "{:.2f}",
                              "光线差时可以降到 0.6")

    def _build_overlay(self, notebook: ttk.Notebook) -> None:
        frame = self._tab(notebook, "遮罩与提示")
        cfg = self.cfg
        self.overlay_enabled = tk.BooleanVar(value=cfg.overlay_enabled)
        self.overlay_dim = tk.DoubleVar(value=cfg.overlay_dim)
        self.overlay_blur_scale = tk.DoubleVar(value=cfg.overlay_blur_scale)
        self.overlay_refresh = tk.DoubleVar(value=cfg.overlay_refresh_seconds)
        self.overlay_show_hint = tk.BooleanVar(value=cfg.overlay_show_hint)
        self.toast_seconds = tk.DoubleVar(value=cfg.toast_seconds)
        self.sound = tk.BooleanVar(value=cfg.sound)
        self.tray_balloon = tk.BooleanVar(value=cfg.tray_balloon)

        row = 0
        ttk.Checkbutton(frame, text="启用全屏模糊遮罩", variable=self.overlay_enabled).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(4, 6)
        )
        row += 1
        row = self._scale_row(frame, row, "压暗程度", self.overlay_dim, 0.0, 0.9, "{:.2f}",
                              "0 = 不变暗，0.9 = 几乎全黑")
        row = self._scale_row(frame, row, "模糊强度", self.overlay_blur_scale, 0.03, 0.30, "{:.2f}",
                              "数值越小越模糊")
        row = self._scale_row(frame, row, "背景刷新间隔（秒）", self.overlay_refresh, 0.0, 5.0, "{:.1f}",
                              "0 = 冻结当前画面；1~2 秒可让背景接近实时（略耗 CPU）")
        ttk.Checkbutton(frame, text="在遮罩里显示解除提示", variable=self.overlay_show_hint).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(10, 2)
        )
        row += 1
        row = self._scale_row(frame, row, "顶部提示显示（秒）", self.toast_seconds, 1.0, 10.0, "{:.1f}")
        ttk.Checkbutton(frame, text="报警提示音", variable=self.sound).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(8, 2)
        )
        row += 1
        ttk.Checkbutton(frame, text="托盘气泡通知", variable=self.tray_balloon).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=2
        )

    def _build_system(self, notebook: ttk.Notebook) -> None:
        frame = self._tab(notebook, "系统")
        cfg = self.cfg
        self.startup = tk.BooleanVar(value=cfg.startup)
        self.dismiss_requires_owner = tk.BooleanVar(value=cfg.dismiss_requires_owner)

        ttk.Checkbutton(frame, text="开机自动启动（静默运行）", variable=self.startup).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(4, 10)
        )

        ttk.Label(frame, text="解除遮挡密码", font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(8, 2)
        )
        self.pin_state = tk.StringVar()
        ttk.Label(frame, textvariable=self.pin_state, foreground="#555555").grid(
            row=2, column=0, columnspan=3, sticky="w"
        )
        ttk.Label(
            frame,
            text="设置后，点击遮罩按钮 / 按解除热键都需要输入密码；\n忘记密码可在 config.json 里删除 dismiss_pin_hash 与 dismiss_pin_salt。",
            foreground="#8a8a8a",
            justify="left",
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 8))
        pin_row = ttk.Frame(frame)
        pin_row.grid(row=4, column=0, columnspan=3, sticky="w")
        ttk.Button(pin_row, text="设置 / 修改…", command=self._edit_pin, width=14).pack(side="left")
        ttk.Button(pin_row, text="清除密码", command=self._clear_pin, width=12).pack(side="left", padx=8)

        ttk.Separator(frame, orient="horizontal").grid(row=5, column=0, columnspan=3, sticky="ew", pady=14)

        ttk.Checkbutton(
            frame,
            text="解除遮挡必须验证主人面部",
            variable=self.dismiss_requires_owner,
        ).grid(row=6, column=0, columnspan=3, sticky="w")
        ttk.Label(
            frame,
            text="开启后，点按钮 / 按解除热键时要求摄像头认出主人本人；\n未登记主人或摄像头不可用时回退到密码。",
            foreground="#8a8a8a",
            justify="left",
        ).grid(row=7, column=0, columnspan=3, sticky="w", pady=(2, 10))

        ttk.Separator(frame, orient="horizontal").grid(row=8, column=0, columnspan=3, sticky="ew", pady=6)

        ttk.Label(frame, text="资源占用（与 ComfyUI / 大模型共存）", font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=9, column=0, columnspan=3, sticky="w", pady=(4, 2)
        )
        ttk.Label(
            frame,
            text="限制 OpenCV 运算线程与检测频率，避免抢占 CPU；本程序不占用 GPU 显存。",
            foreground="#8a8a8a",
            justify="left",
        ).grid(row=10, column=0, columnspan=3, sticky="w", pady=(0, 6))

        row = 11
        ttk.Label(frame, text="运算线程数").grid(row=row, column=0, sticky="w", pady=(4, 0))
        self.cpu_threads = tk.IntVar(value=cfg.cpu_threads)
        ttk.Spinbox(frame, from_=0, to=8, textvariable=self.cpu_threads, width=6).grid(
            row=row, column=1, sticky="w", padx=8, pady=(4, 0)
        )
        ttk.Label(frame, text="0=自动(核数/4)，建议 1~2", foreground="#8a8a8a").grid(
            row=row, column=2, sticky="w"
        )
        row += 1
        ttk.Label(frame, text="检测输入尺寸").grid(row=row, column=0, sticky="w", pady=(4, 0))
        self.detector_input_px = tk.IntVar(value=cfg.detector_input_px)
        ttk.Spinbox(frame, from_=160, to=960, increment=32, textvariable=self.detector_input_px, width=6).grid(
            row=row, column=1, sticky="w", padx=8, pady=(4, 0)
        )
        ttk.Label(frame, text="短边像素，320 足够，256 更省", foreground="#8a8a8a").grid(
            row=row, column=2, sticky="w"
        )
        row += 1
        self.low_power_mode = tk.BooleanVar(value=cfg.low_power_mode)
        ttk.Checkbutton(frame, text="空闲时自动降频（画面没变化就降低检测频率）",
                        variable=self.low_power_mode).grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))
        row += 1
        ttk.Label(frame, text="空闲帧率").grid(row=row, column=0, sticky="w", pady=(4, 0))
        self.idle_fps_limit = tk.DoubleVar(value=cfg.idle_fps_limit)
        ttk.Spinbox(frame, from_=0.5, to=10.0, increment=0.5, textvariable=self.idle_fps_limit, width=6).grid(
            row=row, column=1, sticky="w", padx=8, pady=(4, 0)
        )
        ttk.Label(frame, text="帧/秒，越低越省", foreground="#8a8a8a").grid(row=row, column=2, sticky="w")
        row += 1
        self.power_save_on_battery = tk.BooleanVar(value=cfg.power_save_on_battery)
        ttk.Checkbutton(frame, text="使用电池时更省电", variable=self.power_save_on_battery).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(6, 0)
        )

        ttk.Separator(frame, orient="horizontal").grid(row=row + 1, column=0, columnspan=3, sticky="ew", pady=10)

        ttk.Label(frame, text="全局热键", font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=row + 2, column=0, columnspan=3, sticky="w"
        )
        ttk.Label(
            frame,
            text=f"暂停/恢复：{cfg.hotkey_toggle}\n解除遮挡：{cfg.hotkey_dismiss}\n（热键格式可在 config.json 修改，重启生效）",
            foreground="#555555",
            justify="left",
        ).grid(row=row + 3, column=0, columnspan=3, sticky="w", pady=(2, 0))

        self._refresh_pin_state()

    # ------------------------------------------------------------------
    def _refresh_pin_state(self) -> None:
        if has_pin(self.cfg):
            self.pin_state.set("状态：已设置（解除遮挡时需要输入密码）")
        else:
            self.pin_state.set("状态：未设置（任何人都能点按钮解除）")

    def _persist(self) -> bool:
        try:
            self.cfg.save(self.config_path)
            return True
        except Exception:
            log.exception("保存配置失败")
            messagebox.showerror("保存失败", "写入 config.json 失败，请查看日志。", parent=self.win)
            return False

    def _edit_pin(self) -> None:
        pin = simpledialog.askstring(
            "设置解除密码",
            f"输入 {PIN_MIN_LEN}~{PIN_MAX_LEN} 位数字密码：",
            show="*",
            parent=self.win,
        )
        if pin is None:
            return
        if not valid_pin_format(pin):
            messagebox.showerror("格式错误", f"密码必须是 {PIN_MIN_LEN}~{PIN_MAX_LEN} 位数字。", parent=self.win)
            return
        again = simpledialog.askstring("确认密码", "请再次输入：", show="*", parent=self.win)
        if again != pin:
            messagebox.showerror("两次输入不一致", "密码没有保存，请重试。", parent=self.win)
            return
        set_pin(self.cfg, pin)
        if self._persist():
            self._refresh_pin_state()
            messagebox.showinfo("已设置", "解除遮挡密码已生效。", parent=self.win)

    def _clear_pin(self) -> None:
        if not has_pin(self.cfg):
            return
        if not messagebox.askyesno("清除密码", "确定要清除解除密码吗？", parent=self.win):
            return
        clear_pin(self.cfg)
        if self._persist():
            self._refresh_pin_state()

    # ------------------------------------------------------------------
    def _restore_defaults(self) -> None:
        defaults = Config()
        self.owner_threshold.set(defaults.owner_threshold)
        self.trigger_seconds.set(defaults.trigger_seconds)
        self.clear_seconds.set(defaults.clear_seconds)
        self.cooldown_seconds.set(defaults.cooldown_seconds)
        self.min_face_px.set(defaults.min_face_px)
        self.face_score.set(defaults.face_score)
        self.overlay_enabled.set(defaults.overlay_enabled)
        self.overlay_dim.set(defaults.overlay_dim)
        self.overlay_blur_scale.set(defaults.overlay_blur_scale)
        self.overlay_refresh.set(defaults.overlay_refresh_seconds)
        self.overlay_show_hint.set(defaults.overlay_show_hint)
        self.toast_seconds.set(defaults.toast_seconds)
        self.sound.set(defaults.sound)
        self.tray_balloon.set(defaults.tray_balloon)
        self.startup.set(defaults.startup)
        self.dismiss_requires_owner.set(defaults.dismiss_requires_owner)
        self.cpu_threads.set(defaults.cpu_threads)
        self.detector_input_px.set(defaults.detector_input_px)
        self.idle_fps_limit.set(defaults.idle_fps_limit)
        self.low_power_mode.set(defaults.low_power_mode)
        self.power_save_on_battery.set(defaults.power_save_on_battery)

    def _apply(self) -> None:
        cfg = self.cfg
        cfg.owner_threshold = round(self.owner_threshold.get(), 2)
        cfg.trigger_seconds = round(self.trigger_seconds.get(), 2)
        cfg.clear_seconds = round(self.clear_seconds.get(), 1)
        cfg.cooldown_seconds = round(self.cooldown_seconds.get(), 1)
        cfg.min_face_px = int(round(self.min_face_px.get()))
        cfg.face_score = round(self.face_score.get(), 2)
        cfg.overlay_enabled = bool(self.overlay_enabled.get())
        cfg.overlay_dim = round(self.overlay_dim.get(), 2)
        cfg.overlay_blur_scale = round(self.overlay_blur_scale.get(), 2)
        cfg.overlay_refresh_seconds = round(self.overlay_refresh.get(), 1)
        cfg.overlay_show_hint = bool(self.overlay_show_hint.get())
        cfg.toast_seconds = round(self.toast_seconds.get(), 1)
        cfg.sound = bool(self.sound.get())
        cfg.tray_balloon = bool(self.tray_balloon.get())
        cfg.dismiss_requires_owner = bool(self.dismiss_requires_owner.get())
        try:
            cfg.cpu_threads = int(self.cpu_threads.get())
        except (tk.TclError, ValueError):
            cfg.cpu_threads = 2
        try:
            cfg.detector_input_px = int(self.detector_input_px.get())
        except (tk.TclError, ValueError):
            cfg.detector_input_px = 320
        try:
            cfg.idle_fps_limit = round(float(self.idle_fps_limit.get()), 1)
        except (tk.TclError, ValueError):
            cfg.idle_fps_limit = 2.0
        cfg.low_power_mode = bool(self.low_power_mode.get())
        cfg.power_save_on_battery = bool(self.power_save_on_battery.get())
        new_startup = bool(self.startup.get())
        if new_startup != cfg.startup:
            if not set_startup(new_startup):
                messagebox.showwarning("开机自启", "写入注册表失败，请查看日志。", parent=self.win)
            else:
                cfg.startup = new_startup
        cfg.validate()

    def _save(self) -> None:
        self._apply()
        if not self._persist():
            return
        try:
            self.on_saved()
        except Exception:
            log.exception("设置保存回调失败")
        self.close()

    def close(self) -> None:
        try:
            self.win.destroy()
        except Exception:
            pass
