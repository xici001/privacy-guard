"""“登记主人”窗口：实时预览 + 自动采集多个角度的人脸特征。"""

from __future__ import annotations

import logging
import time
import tkinter as tk

import cv2
from PIL import Image, ImageTk

from .camera import open_camera
from .config import Config
from .detector import FaceEngine
from .owner import OwnerProfile
from .paths import PROFILE_PATH

log = logging.getLogger(__name__)

PREVIEW_W, PREVIEW_H = 720, 540
TARGET_SAMPLES = 24
MIN_SAMPLES = 6


class EnrollmentWindow:
    """采集窗口。acquire 的摄像头由窗口独占，关闭时释放。"""

    def __init__(
        self,
        root: tk.Tk,
        cfg: Config,
        engine: FaceEngine,
        on_saved,
        on_closed,
        profile_path=PROFILE_PATH,
    ):
        self.root = root
        self.cfg = cfg
        self.engine = engine
        self.on_saved = on_saved
        self.on_closed = on_closed
        self.profile_path = profile_path
        self.profile = OwnerProfile(source="camera")
        self.target = TARGET_SAMPLES
        self.min_samples = MIN_SAMPLES
        self._cap = None
        self._photo: ImageTk.PhotoImage | None = None
        self._closed = False
        self._collecting = True
        self._last_sample_at = 0.0
        self._last_seen_at = time.monotonic()
        self._tick_job: str | None = None
        self._last_frame: "cv2.Mat | None" = None
        self._last_hit = None

        self._build_ui()
        self._open_camera()
        self._tick()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Privacy Guard · 登记主人")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.win = win

        wrap = tk.Frame(win, padx=18, pady=14)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap,
            text="请正对摄像头，并缓慢改变表情和头部角度",
            font=("Microsoft YaHei UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            wrap,
            text="程序会自动采集 24 个样本；采集完成后点击“保存并启用”。",
            font=("Microsoft YaHei UI", 10),
            fg="#666666",
        ).pack(anchor="w", pady=(2, 10))

        self.preview = tk.Label(wrap, width=PREVIEW_W, height=PREVIEW_H, bg="#101014")
        self.preview.pack()

        self.status_var = tk.StringVar(value="正在打开摄像头…")
        tk.Label(
            wrap,
            textvariable=self.status_var,
            font=("Microsoft YaHei UI", 11),
            fg="#2c3e50",
            anchor="w",
        ).pack(fill="x", pady=(10, 0))

        bar_row = tk.Frame(wrap)
        bar_row.pack(fill="x", pady=(6, 10))
        self.progress = tk.Canvas(bar_row, height=12, bg="#e6e6e6", highlightthickness=0)
        self.progress.pack(fill="x", side="left", expand=True)
        self.progress.bind("<Configure>", lambda _e: self._draw_progress())

        buttons = tk.Frame(wrap)
        buttons.pack(fill="x")
        self.retry_btn = tk.Button(buttons, text="重新采集", command=self._reset, width=12)
        self.retry_btn.pack(side="left")
        self.save_btn = tk.Button(
            buttons,
            text="保存并启用",
            command=self._save,
            width=14,
            state="disabled",
            bg="#2d8a4e",
            fg="white",
            activebackground="#256f40",
            activeforeground="white",
        )
        self.save_btn.pack(side="left", padx=8)
        tk.Button(buttons, text="取消", command=self.close, width=10).pack(side="right")

        self.count_var = tk.StringVar(value="0 / 24")
        tk.Label(buttons, textvariable=self.count_var, fg="#555555").pack(side="right", padx=10)

    # ------------------------------------------------------------------
    def _open_camera(self) -> None:
        self._cap = open_camera(self.cfg.camera_index, self.cfg.frame_width, self.cfg.frame_height, 20)
        if self._cap is None:
            self.status_var.set("无法打开摄像头，请检查是否被其它程序占用。")
            self._collecting = False

    def _tick(self) -> None:
        if self._closed:
            return
        self._tick_job = self.root.after(40, self._tick)
        if self._cap is None:
            return
        ok, frame = self._cap.read()
        if not ok or frame is None or frame.size == 0:
            self.status_var.set("读取摄像头画面失败，稍后重试…")
            return
        self._last_frame = frame
        self._process(frame)

    def _process(self, frame) -> None:
        now = time.monotonic()
        try:
            detected = self.engine.detect(frame)
        except Exception:
            log.exception("登记窗口检测人脸失败")
            return

        # 只处理画面里最大的一张脸
        best = None
        if detected:
            best = max(detected, key=lambda item: item[1].box[2] * item[1].box[3])
            x, y, w, h = best[1].box
            color = (0, 200, 0) if best[1].attending else (0, 165, 255)
            cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
            cv2.putText(frame, f"face {best[1].score:.2f}", (x, max(18, y - 8)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.6, color, 2, cv2.LINE_AA)
            self._last_seen_at = now

        if best is not None and best[1].attending and self._collecting:
            if now - self._last_sample_at >= 0.30:
                try:
                    emb = self.engine.embedding(frame, best[0])
                except Exception:
                    log.warning("采集特征失败", exc_info=True)
                else:
                    self.profile.add(emb)
                    self._last_sample_at = now
                    self._last_hit = best[1]
                    if self.profile.count >= self.target:
                        self._collecting = False
        self._update_ui(now)
        self._show(frame)

    def _update_ui(self, now: float) -> None:
        count = self.profile.count
        self.count_var.set(f"{count} / {self.target}")
        self._draw_progress()
        if count >= self.min_samples:
            self.save_btn.configure(state="normal")
        if self._collecting:
            if now - self._last_seen_at > 2.5:
                self.status_var.set("没有检测到正对屏幕的人脸，请靠近一些并看向摄像头。")
            elif count > 0:
                self.status_var.set("正在采集…请小幅改变表情/角度，让样本更丰富。")
            else:
                self.status_var.set("请正对摄像头，保持约 40~80 厘米距离。")
        else:
            self.status_var.set("采集完成！点击“保存并启用”写入主人档案。")

    def _draw_progress(self) -> None:
        self.progress.delete("all")
        width = max(20, self.progress.winfo_width())
        height = int(self.progress["height"])
        ratio = min(1.0, self.profile.count / self.target)
        self.progress.create_rectangle(0, 0, int(width * ratio), height, fill="#2d8a4e", outline="")

    def _show(self, frame) -> None:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb).resize((PREVIEW_W, PREVIEW_H), Image.BILINEAR)
        photo = ImageTk.PhotoImage(image)
        self.preview.configure(image=photo)
        self._photo = photo

    def _reset(self) -> None:
        self.profile = OwnerProfile(source="camera")
        self._collecting = True
        self._last_sample_at = 0.0
        self.save_btn.configure(state="disabled")
        self.count_var.set(f"0 / {self.target}")
        self._draw_progress()

    def _save(self) -> None:
        if self.profile.count < self.min_samples:
            return
        try:
            self.profile.save(self.profile_path, threshold=self.cfg.owner_threshold)
        except Exception:
            log.exception("保存主人档案失败")
            self.status_var.set("保存失败，请查看日志。")
            return
        quality = self.profile.pairwise_min()
        log.info("登记完成：%d 个样本，样本间最小相似度 %.3f", self.profile.count, quality)
        try:
            self.on_saved(self.profile)
        finally:
            self.close()

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._tick_job is not None:
            try:
                self.root.after_cancel(self._tick_job)
            except Exception:
                pass
            self._tick_job = None
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        try:
            self.win.destroy()
        except Exception:
            pass
        try:
            self.on_closed()
        except Exception:
            log.exception("登记窗口关闭回调失败")
