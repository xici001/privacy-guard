"""全屏模糊遮罩 + 顶部提示条。

实现要点：
- 用 Tk 无边框置顶窗口覆盖所有显示器（按虚拟桌面几何）；
- 目标窗口设置 WDA_EXCLUDEFROMCAPTURE，使截屏接口（mss/BitBlt）拍不到遮罩本身，
  从而可以把“桌面被虚化后的画面”当作遮罩背景，而不是拍到自己的黑屏；
- 截图 + 模糊在后台线程做，Tk 线程只负责贴图，避免界面卡顿；
- 第一次截图发生在遮罩窗口创建之前，即使系统不支持排除捕获也不会自我递归。
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import tkinter as tk

import cv2
import numpy as np
from PIL import Image, ImageTk

from .config import Config
from .winutil import primary_screen, virtual_screen

log = logging.getLogger(__name__)

WDA_EXCLUDEFROMCAPTURE = 0x11
ALERT_TITLE = "检测到有人偷窥屏幕"
BANNER_FONT = ("Microsoft YaHei UI", 30, "bold")
SUB_FONT = ("Microsoft YaHei UI", 13)
BUTTON_FONT = ("Microsoft YaHei UI", 13, "bold")


# ---------------------------------------------------------------------- 图像
def grab_virtual_screen(rect: tuple[int, int, int, int] | None = None) -> np.ndarray | None:
    """截取整个虚拟桌面，返回 BGR 数组；失败返回 None。"""
    x, y, w, h = rect or virtual_screen()
    try:
        import mss

        with mss.MSS() as sct:
            raw = sct.grab({"left": x, "top": y, "width": w, "height": h})
            arr = np.asarray(raw)  # BGRA
            return np.ascontiguousarray(arr[:, :, :3])
    except Exception:
        log.warning("mss 截屏失败，尝试 Pillow", exc_info=True)
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
        return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    except Exception:
        log.exception("截屏失败")
        return None


def make_blur_image(bgr: np.ndarray, scale: float = 0.12, dim: float = 0.45) -> Image.Image:
    """把整屏画面做强模糊并压暗，返回 RGB 的 PIL Image（原始尺寸）。"""
    h, w = bgr.shape[:2]
    sw = max(16, int(w * scale))
    sh = max(16, int(h * scale))
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA)
    # 固定 sigma 在缩小图上做，放大后等效于非常大的模糊半径
    small = cv2.GaussianBlur(small, (0, 0), 2.2)
    big = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    if dim > 0:
        big = (big.astype(np.float32) * (1.0 - dim)).astype(np.uint8)
    return Image.fromarray(cv2.cvtColor(big, cv2.COLOR_BGR2RGB))


# ---------------------------------------------------------------------- 遮罩
class BlurOverlay:
    """全屏模糊遮罩，只能在 Tk 主线程调用 show/hide。"""

    def __init__(self, root: tk.Tk, cfg: Config, on_dismiss):
        self.root = root
        self.cfg = cfg
        self.on_dismiss = on_dismiss
        self._window: tk.Toplevel | None = None
        self._label: tk.Label | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        self._queue: "queue.Queue[Image.Image]" = queue.Queue(maxsize=2)
        self._poll_job: str | None = None
        self._window_rect = (0, 0, 0, 0)
        self._excluded = False
        self._visible_since = 0.0

    # ------------------------------------------------------------------
    @property
    def visible(self) -> bool:
        return self._window is not None

    def show(self, reason: str = "") -> None:
        if self.visible:
            return
        rect = virtual_screen()
        # 先在遮罩出现前抓一帧，保证背景一定是“被遮住之前的桌面”
        first = grab_virtual_screen(rect)
        self._window_rect = rect
        self._build_window(rect, reason)
        self._visible_since = time.monotonic()
        self._stop.clear()
        self._start_worker(first)

    def hide(self) -> None:
        self._stop.set()
        if self._poll_job is not None:
            try:
                self.root.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass
            self._window = None
            self._label = None
            self._photo = None
        log.info("模糊遮罩已关闭")

    # ------------------------------------------------------------------
    def _build_window(self, rect: tuple[int, int, int, int], reason: str) -> None:
        x, y, w, h = rect
        win = tk.Toplevel(self.root)
        win.title("Privacy Guard")
        win.overrideredirect(True)
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.configure(bg="#000000")
        win.attributes("-topmost", True)
        try:
            win.attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        self._excluded = self._exclude_from_capture(win)

        label = tk.Label(win, bg="#000000", bd=0, highlightthickness=0)
        label.place(x=0, y=0, width=w, height=h)
        self._label = label

        # 提示面板放在主显示器中央
        pw, ph = primary_screen()
        px = int(pw / 2) - x
        py = int(ph / 2) - y
        panel = tk.Frame(win, bg="#141416", bd=0, highlightthickness=2, highlightbackground="#e5484d")
        panel.place(x=px, y=py, anchor="center")

        tk.Label(
            panel,
            text=f"⚠  {ALERT_TITLE}",
            font=BANNER_FONT,
            fg="#ffffff",
            bg="#141416",
            padx=36,
            pady=18,
        ).pack()
        wrap = max(320, int(pw * 0.55))
        if reason:
            tk.Label(
                panel,
                text=reason,
                font=SUB_FONT,
                fg="#c9c9cf",
                bg="#141416",
                padx=24,
                pady=2,
                wraplength=wrap,
                justify="center",
            ).pack()
        if self.cfg.overlay_show_hint:
            tk.Label(
                panel,
                text=f"屏幕内容已模糊 · 按 {self._hotkey_text()} 或点击下方按钮解除",
                font=SUB_FONT,
                fg="#9a9aa2",
                bg="#141416",
                padx=24,
                pady=10,
                wraplength=wrap,
                justify="center",
            ).pack()
        tk.Button(
            panel,
            text="我已知晓，解除遮挡",
            font=BUTTON_FONT,
            fg="#ffffff",
            bg="#c0392b",
            activebackground="#e74c3c",
            activeforeground="#ffffff",
            relief="flat",
            padx=26,
            pady=8,
            command=self._dismiss_clicked,
        ).pack(pady=(6, 20))

        # 点击画面任意处把遮罩提到最前，防止被其它置顶窗口盖住
        win.bind("<Button-1>", lambda _e: self._raise())
        win.protocol("WM_DELETE_WINDOW", self._dismiss_clicked)
        self._window = win
        self._raise()
        log.warning("已显示模糊遮罩：%s", reason or ALERT_TITLE)

    def _hotkey_text(self) -> str:
        raw = self.cfg.hotkey_dismiss or "<ctrl>+<alt>+u"
        parts = [p.strip("<>").capitalize() for p in raw.split("+") if p.strip("<>")]
        return "+".join(parts) if parts else "Ctrl+Alt+U"

    def _dismiss_clicked(self) -> None:
        try:
            self.on_dismiss()
        except Exception:
            log.exception("解除遮罩回调失败")

    def _raise(self) -> None:
        if self._window is not None:
            try:
                self._window.lift()
                self._window.attributes("-topmost", True)
            except tk.TclError:
                pass

    def _exclude_from_capture(self, win: tk.Toplevel) -> bool:
        """让遮罩不出现在截屏结果里，这样刷新时不会拍到自身。"""
        try:
            import ctypes

            win.update_idletasks()
            user32 = ctypes.windll.user32
            hwnd = user32.GetAncestor(win.winfo_id(), 2)  # GA_ROOT
            if not hwnd:
                hwnd = win.winfo_id()
            return bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
        except Exception:
            log.debug("设置排除捕获失败", exc_info=True)
            return False

    # ------------------------------------------------------------------ 图像更新
    def _start_worker(self, first: np.ndarray | None) -> None:
        cfg = self.cfg
        refresh = cfg.overlay_refresh_seconds if self._excluded else 0.0
        self._queue = queue.Queue(maxsize=2)

        def work() -> None:
            if first is not None:
                self._push(make_blur_image(first, cfg.overlay_blur_scale, cfg.overlay_dim))
            if refresh <= 0:
                return
            while not self._stop.wait(refresh):
                shot = grab_virtual_screen(self._window_rect)
                if shot is None:
                    continue
                self._push(make_blur_image(shot, cfg.overlay_blur_scale, cfg.overlay_dim))

        self._worker = threading.Thread(target=work, name="overlay-blur", daemon=True)
        self._worker.start()
        self._schedule_poll()

    def _push(self, image: Image.Image) -> None:
        try:
            if self._queue.full():
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass
            self._queue.put_nowait(image)
        except Exception:
            pass

    def _schedule_poll(self) -> None:
        if self._window is None:
            return
        self._poll_job = self.root.after(40, self._poll)

    def _poll(self) -> None:
        self._poll_job = None
        if self._window is None:
            return
        image = None
        try:
            image = self._queue.get_nowait()
        except queue.Empty:
            pass
        if image is not None and self._label is not None:
            try:
                photo = ImageTk.PhotoImage(image)
                self._label.configure(image=photo)
                self._photo = photo  # 保留引用，旧的由 Tk 回收
            except Exception:
                log.exception("更新遮罩背景失败")
        self._poll_job = self.root.after(60, self._poll)


# ---------------------------------------------------------------------- 提示条
class Toast:
    """顶部居中的小提示条，自动消失。"""

    def __init__(self, root: tk.Tk):
        self.root = root
        self._window: tk.Toplevel | None = None
        self._label: tk.Label | None = None
        self._job: str | None = None

    def show(self, text: str, seconds: float = 3.5) -> None:
        if self._window is None:
            pw, _ = primary_screen()
            w, h = 520, 72
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#c0392b")
            win.geometry(f"{w}x{h}+{(pw - w) // 2}+28")
            label = tk.Label(
                win,
                text=text,
                fg="#ffffff",
                bg="#c0392b",
                font=("Microsoft YaHei UI", 15, "bold"),
            )
            label.pack(expand=True, fill="both")
            self._window = win
            self._label = label
        if self._label is not None:
            self._label.configure(text=text)
            self._window.lift()
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.root.after(int(max(0.5, seconds) * 1000), self.hide)

    def hide(self) -> None:
        self._job = None
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass
            self._window = None
            self._label = None
