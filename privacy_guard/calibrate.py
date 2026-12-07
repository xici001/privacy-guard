"""阈值校准窗口：用真实摄像头测“本人 / 他人”的相似度分布，给出建议 owner_threshold。"""

from __future__ import annotations

import logging
import statistics
import time
import tkinter as tk
from tkinter import messagebox
from typing import Callable

import cv2
from PIL import Image, ImageTk

from .camera import open_camera
from .config import Config
from .detector import FaceEngine
from .owner import OwnerProfile
from .paths import PROFILE_PATH

log = logging.getLogger(__name__)

PREVIEW_W, PREVIEW_H = 640, 480
MEASURE_SECONDS = 5.0
QUICK_ENROLL_SECONDS = 4.0
QUICK_ENROLL_SAMPLES = 12


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * pct / 100.0
    lower = int(k)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (k - lower)


def suggest_threshold(
    owner_samples: list[float],
    other_samples: list[float],
    default: float = 0.40,
) -> tuple[float, str]:
    """根据两组相似度给出建议阈值与说明（纯函数，便于测试）。"""
    if not owner_samples and not other_samples:
        return default, "还没有样本，先分别测量本人和他人"

    if owner_samples and other_samples:
        owner_low = _percentile(owner_samples, 10)
        other_high = _percentile(other_samples, 90)
        if other_high >= owner_low:
            return default, (
                f"两组样本重叠（本人低端 {owner_low:.2f} ≥ 他人高端 {other_high:.2f}），"
                f"建议保持默认 {default:.2f} 并改善光线/角度"
            )
        value = round(min(0.55, max(0.30, (owner_low + other_high) / 2)), 2)
        return value, (
            f"本人低端 {owner_low:.2f}，他人高端 {other_high:.2f}，取中间值 {value:.2f}"
        )

    if owner_samples:
        value = round(min(0.45, max(0.30, min(owner_samples) - 0.05)), 2)
        return value, f"只测了本人（最低 {min(owner_samples):.2f}），建议阈值 {value:.2f}"

    value = round(min(0.55, max(0.35, max(other_samples) + 0.05)), 2)
    return value, f"只测了他人（最高 {max(other_samples):.2f}），建议阈值 {value:.2f}"


class CalibrationWindow:
    """独占摄像头的校准窗口；关闭后由 App 恢复监控。"""

    def __init__(
        self,
        root: tk.Tk,
        cfg: Config,
        engine: FaceEngine,
        profile: OwnerProfile | None,
        on_profile_saved: Callable[[OwnerProfile], None],
        on_closed: Callable[[], None],
        config_path,
        profile_path=PROFILE_PATH,
    ):
        self.root = root
        self.cfg = cfg
        self.engine = engine
        self.profile = profile
        self.on_profile_saved = on_profile_saved
        self.on_closed = on_closed
        self.config_path = config_path
        self.profile_path = profile_path

        self.samples_owner: list[float] = []
        self.samples_other: list[float] = []
        self.suggestion: float | None = None
        self._mode: str | None = None
        self._deadline = 0.0
        self._enroll_samples: list = []
        self._last_enroll = 0.0
        self._cap = None
        self._photo: ImageTk.PhotoImage | None = None
        self._closed = False
        self._tick_job: str | None = None
        self._last_sim = -1.0

        self._build_ui()
        self._open_camera()
        self._tick()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Privacy Guard · 阈值校准")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.win = win

        wrap = tk.Frame(win, padx=16, pady=12)
        wrap.pack(fill="both", expand=True)

        tk.Label(wrap, text="用真实画面校准主人相似度阈值", font=("Microsoft YaHei UI", 15, "bold")).pack(anchor="w")
        tk.Label(
            wrap,
            text="先像平时一样坐着测“本人”，再请同事面对摄像头测“他人”，最后应用建议值。",
            foreground="#666666",
        ).pack(anchor="w", pady=(2, 8))

        self.preview = tk.Label(wrap, bg="#101014", width=PREVIEW_W, height=PREVIEW_H)
        self.preview.pack()

        self.live_var = tk.StringVar(value="正在打开摄像头…")
        tk.Label(wrap, textvariable=self.live_var, font=("Consolas", 12), anchor="w").pack(fill="x", pady=(8, 2))

        self.stats_var = tk.StringVar(value="")
        tk.Label(wrap, textvariable=self.stats_var, font=("Microsoft YaHei UI", 10), fg="#555555",
                 anchor="w", justify="left").pack(fill="x")

        self.result_var = tk.StringVar(value="")
        tk.Label(wrap, textvariable=self.result_var, font=("Microsoft YaHei UI", 11, "bold"), fg="#1f6f43",
                 anchor="w", justify="left").pack(fill="x", pady=(6, 8))

        buttons = tk.Frame(wrap)
        buttons.pack(fill="x")
        self.btn_owner = tk.Button(buttons, text="测量本人（5 秒）", command=lambda: self._start("owner"), width=16)
        self.btn_owner.pack(side="left")
        self.btn_other = tk.Button(buttons, text="测量他人（5 秒）", command=lambda: self._start("other"), width=16)
        self.btn_other.pack(side="left", padx=6)
        self.btn_enroll = tk.Button(buttons, text="快速登记（4 秒）", command=lambda: self._start("enroll"), width=16)
        self.btn_enroll.pack(side="left", padx=6)
        self.btn_apply = tk.Button(buttons, text="应用建议阈值", command=self._apply, width=14,
                                   bg="#2d8a4e", fg="white", activebackground="#256f40", activeforeground="white")
        self.btn_apply.pack(side="right")
        tk.Button(buttons, text="关闭", command=self.close, width=8).pack(side="right", padx=8)

        if self.profile is None:
            self.btn_owner.configure(state="disabled")
            self.btn_other.configure(state="disabled")
            self.live_var.set("还没有主人档案：先点“快速登记”，或关闭窗口去托盘登记。")
        else:
            self.btn_enroll.pack_forget()

    # ------------------------------------------------------------------
    def _open_camera(self) -> None:
        self._cap = open_camera(self.cfg.camera_index, self.cfg.frame_width, self.cfg.frame_height, 20)
        if self._cap is None:
            self.live_var.set("无法打开摄像头，请检查是否被其它程序占用。")

    def _tick(self) -> None:
        if self._closed:
            return
        self._tick_job = self.root.after(40, self._tick)
        if self._cap is None:
            return
        ok, frame = self._cap.read()
        if not ok or frame is None or frame.size == 0:
            self.live_var.set("读取摄像头失败…")
            return

        analysis = self.engine.analyze(frame, self.profile, self.cfg.owner_threshold)
        sims = [f.similarity for f in analysis.faces if f.similarity is not None]
        best = max(sims) if sims else -1.0
        self._last_sim = best
        self._update_live(best, analysis.face_count)

        now = time.monotonic()
        if self._mode == "owner" and best >= 0:
            self.samples_owner.append(round(best, 3))
        elif self._mode == "other" and best >= 0:
            self.samples_other.append(round(best, 3))
        elif self._mode == "enroll":
            self._collect_enroll(frame, analysis, now)

        if self._mode in ("owner", "other") and now >= self._deadline:
            self._finish_measure()
        elif self._mode == "enroll" and (now >= self._deadline or len(self._enroll_samples) >= QUICK_ENROLL_SAMPLES):
            self._finish_enroll()

        self._refresh_stats()
        self._show(frame)

    def _collect_enroll(self, frame, analysis, now: float) -> None:
        if now - self._last_enroll < 0.25:
            return
        candidates = [f for f in analysis.faces if f.attending]
        if len(candidates) != 1:
            return
        hit = candidates[0]
        row = None
        # 通过重新检测拿到 YuNet 原始行（embedding 需要关键点）
        for raw, face in self.engine.detect(frame):
            if face.box == hit.box:
                row = raw
                break
        if row is None:
            return
        try:
            self._enroll_samples.append(self.engine.embedding(frame, row))
            self._last_enroll = now
        except Exception:
            log.warning("校准窗口采集特征失败", exc_info=True)

    def _finish_enroll(self) -> None:
        self._mode = None
        if len(self._enroll_samples) < 6:
            self.live_var.set(f"只采到 {len(self._enroll_samples)} 个样本，请正对摄像头重试。")
            return
        profile = OwnerProfile(source="calibration")
        for emb in self._enroll_samples:
            profile.add(emb)
        try:
            profile.save(self.profile_path, threshold=self.cfg.owner_threshold)
        except Exception:
            log.exception("校准窗口保存档案失败")
            self.live_var.set("保存主人档案失败，请查看日志。")
            return
        self.profile = profile
        self.on_profile_saved(profile)
        self.btn_owner.configure(state="normal")
        self.btn_other.configure(state="normal")
        self.btn_enroll.pack_forget()
        self.live_var.set(f"快速登记完成：{profile.count} 个样本，现在可以测量本人/他人。")

    def _update_live(self, best: float, faces: int) -> None:
        if self.profile is None:
            self.live_var.set(f"画面 {faces} 张脸 · 尚未登记主人")
            return
        text = f"画面 {faces} 张脸 · 当前最大相似度 {best:.2f} · 阈值 {self.cfg.owner_threshold:.2f}"
        if self._mode == "owner":
            text += f" · 测量本人中（剩 {max(0.0, self._deadline - time.monotonic()):.1f}s）"
        elif self._mode == "other":
            text += f" · 测量他人中（剩 {max(0.0, self._deadline - time.monotonic()):.1f}s）"
        elif self._mode == "enroll":
            text += f" · 快速登记中（{len(self._enroll_samples)}/{QUICK_ENROLL_SAMPLES}）"
        self.live_var.set(text)

    def _refresh_stats(self) -> None:
        parts = []
        if self.samples_owner:
            parts.append(
                f"本人 {len(self.samples_owner)} 帧：最低 {min(self.samples_owner):.2f} / "
                f"平均 {statistics.fmean(self.samples_owner):.2f} / 最高 {max(self.samples_owner):.2f}"
            )
        if self.samples_other:
            parts.append(
                f"他人 {len(self.samples_other)} 帧：最低 {min(self.samples_other):.2f} / "
                f"平均 {statistics.fmean(self.samples_other):.2f} / 最高 {max(self.samples_other):.2f}"
            )
        self.stats_var.set("   |   ".join(parts) if parts else "还没有测量数据")

        value, reason = suggest_threshold(self.samples_owner, self.samples_other, self.cfg.owner_threshold)
        self.suggestion = value if (self.samples_owner or self.samples_other) else None
        if self.suggestion is None:
            self.result_var.set("")
        else:
            self.result_var.set(f"建议阈值 {value:.2f} —— {reason}")

    def _start(self, mode: str) -> None:
        if self._cap is None:
            return
        if mode == "enroll" and self.profile is not None:
            return
        if mode in ("owner", "other") and self.profile is None:
            return
        self._mode = mode
        now = time.monotonic()
        if mode == "enroll":
            self._enroll_samples = []
            self._last_enroll = 0.0
            self._deadline = now + QUICK_ENROLL_SECONDS
        else:
            self._deadline = now + MEASURE_SECONDS

    def _finish_measure(self) -> None:
        mode = self._mode
        self._mode = None
        count = len(self.samples_owner if mode == "owner" else self.samples_other)
        self.live_var.set(f"测量结束，共 {count} 帧。可以再测另一组，或应用建议值。")
        self._refresh_stats()

    def _apply(self) -> None:
        if self.suggestion is None:
            messagebox.showinfo("没有数据", "请先测量本人或他人。", parent=self.win)
            return
        old = self.cfg.owner_threshold
        self.cfg.owner_threshold = float(self.suggestion)
        try:
            self.cfg.save(self.config_path)
        except Exception:
            log.exception("校准后保存配置失败")
            self.cfg.owner_threshold = old
            messagebox.showerror("保存失败", "写入 config.json 失败，请查看日志。", parent=self.win)
            return
        self.result_var.set(f"已应用阈值 {self.cfg.owner_threshold:.2f}（原 {old:.2f}），立即生效。")

    # ------------------------------------------------------------------
    def _show(self, frame) -> None:
        display = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(display).resize((PREVIEW_W, PREVIEW_H), Image.BILINEAR)
        photo = ImageTk.PhotoImage(image)
        self.preview.configure(image=photo)
        self._photo = photo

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
            log.exception("校准窗口关闭回调失败")
