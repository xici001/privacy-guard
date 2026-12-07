"""解除遮挡前的“主人本人”人脸验证对话框。"""

from __future__ import annotations

import logging
import time
import tkinter as tk
from tkinter import ttk
from typing import Callable

from .config import Config
from .winutil import primary_screen

log = logging.getLogger(__name__)

RESULT_OWNER = "owner"
RESULT_PIN = "pin"
RESULT_CANCEL = "cancel"


class OwnerVerifyDialog:
    """轮询监控线程给出的实时相似度，连续两帧达标才放行。"""

    @staticmethod
    def ask(
        root: tk.Tk,
        cfg: Config,
        similarity_getter: Callable[[], float],
        timeout: float = 8.0,
        allow_pin: bool = False,
    ) -> str:
        win = tk.Toplevel(root)
        win.title("Privacy Guard · 验证主人身份")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        pw, _ph = primary_screen()
        width, height = 460, 250
        win.geometry(f"{width}x{height}+{max(0, (pw - width) // 2)}+220")

        result = {"choice": RESULT_CANCEL}
        state = {"ok_frames": 0, "closed": False, "start": time.monotonic()}

        ttk.Label(win, text="请正对摄像头验证主人身份", font=("Microsoft YaHei UI", 14, "bold")).pack(pady=(18, 2))
        ttk.Label(
            win,
            text="验证通过后自动解除遮挡；也可以改用密码解除。",
            foreground="#777777",
        ).pack()

        value_var = tk.StringVar(value="正在读取摄像头…")
        ttk.Label(win, textvariable=value_var, font=("Consolas", 12)).pack(pady=(12, 4))

        bar = tk.Canvas(win, height=10, bg="#e6e6e6", highlightthickness=0)
        bar.pack(fill="x", padx=40)

        threshold = float(cfg.owner_threshold)

        def draw_bar(sim: float) -> None:
            bar.delete("all")
            width_px = max(20, bar.winfo_width())
            ratio = max(0.0, min(1.0, sim / max(0.01, threshold)))
            color = "#2d8a4e" if sim >= threshold else "#d08b1e"
            bar.create_rectangle(0, 0, int(width_px * ratio), 10, fill=color, outline="")

        def finish(choice: str) -> None:
            if state["closed"]:
                return
            state["closed"] = True
            result["choice"] = choice
            try:
                win.destroy()
            except Exception:
                pass

        def poll() -> None:
            if state["closed"]:
                return
            try:
                sim = float(similarity_getter())
            except Exception:
                sim = -1.0
            if sim < 0:
                value_var.set("还没有检测到人脸，请靠近摄像头")
                state["ok_frames"] = 0
            else:
                value_var.set(f"相似度 {sim:.2f}   需要 ≥ {threshold:.2f}")
                draw_bar(sim)
                if sim >= threshold:
                    state["ok_frames"] += 1
                    if state["ok_frames"] >= 2:
                        finish(RESULT_OWNER)
                        return
                else:
                    state["ok_frames"] = 0
            if time.monotonic() - state["start"] >= timeout:
                value_var.set("验证超时，请重试或改用密码")
                finish(RESULT_CANCEL)
                return
            win.after(120, poll)

        row = ttk.Frame(win)
        row.pack(pady=14)
        if allow_pin:
            ttk.Button(row, text="改用密码", command=lambda: finish(RESULT_PIN), width=12).pack(side="left", padx=6)
        ttk.Button(row, text="取消", command=lambda: finish(RESULT_CANCEL), width=10).pack(side="left", padx=6)

        win.bind("<Escape>", lambda _e: finish(RESULT_CANCEL))
        win.protocol("WM_DELETE_WINDOW", lambda: finish(RESULT_CANCEL))
        try:
            win.grab_set()
        except tk.TclError:
            pass
        win.after(80, poll)
        win.wait_window()
        return result["choice"]
