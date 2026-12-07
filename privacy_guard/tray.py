"""系统托盘图标与菜单。

菜单回调只往命令队列里放消息，真正的动作都由 Tk 主线程处理。
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Callable

import pystray
from PIL import Image, ImageDraw

from .winutil import startup_enabled

log = logging.getLogger(__name__)


def make_icon(state: str = "idle") -> Image.Image:
    """用代码画一个盾牌图标，不依赖外部图片。"""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    colors = {
        "idle": (46, 160, 67, 255),
        "paused": (128, 128, 128, 255),
        "alert": (214, 48, 49, 255),
    }
    fill = colors.get(state, colors["idle"])
    # 盾牌外形
    points = [(32, 3), (58, 13), (58, 32), (32, 61), (6, 32), (6, 13)]
    draw.polygon(points, fill=fill)
    # 中间一只眼睛
    draw.ellipse((18, 24, 46, 42), fill=(255, 255, 255, 235))
    draw.ellipse((26, 28, 38, 40), fill=(30, 30, 34, 255))
    draw.ellipse((31, 30, 35, 34), fill=(255, 255, 255, 255))
    return img


class TrayIcon:
    def __init__(self, commands: "queue.Queue[str]", status_text: Callable[[], str]):
        self.commands = commands
        self._status_text = status_text
        self._icon: pystray.Icon | None = None
        self._state = "idle"
        self._images = {name: make_icon(name) for name in ("idle", "paused", "alert")}

    # ------------------------------------------------------------------
    def start(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem(lambda _item: self._status_text(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("暂停 / 恢复监控", lambda: self._send("toggle")),
            pystray.MenuItem("立即解除遮挡", lambda: self._send("dismiss")),
            pystray.MenuItem("登记主人面部…", lambda: self._send("enroll")),
            pystray.MenuItem("阈值校准…", lambda: self._send("calibrate")),
            pystray.MenuItem("设置…", lambda: self._send("settings")),
            pystray.MenuItem("打开监控预览", lambda: self._send("preview")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("打开配置文件", lambda: self._send("open_config")),
            pystray.MenuItem("打开日志", lambda: self._send("open_log")),
            pystray.MenuItem(
                "开机自启动",
                lambda: self._send("toggle_startup"),
                checked=lambda _item: startup_enabled(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", lambda: self._send("quit")),
        )
        icon = pystray.Icon("privacy_guard", self._images["idle"], "Privacy Guard · 防偷窥监控", menu)
        self._icon = icon
        threading.Thread(target=self._run, name="tray", daemon=True).start()

    def _run(self) -> None:
        try:
            self._icon.run()  # type: ignore[union-attr]
        except Exception:
            log.exception("托盘图标运行失败")

    def _send(self, command: str) -> None:
        try:
            self.commands.put_nowait(command)
        except queue.Full:
            log.warning("命令队列已满，忽略 %s", command)

    # ------------------------------------------------------------------
    def set_state(self, state: str) -> None:
        changed = state != self._state
        self._state = state
        if self._icon is not None:
            try:
                if changed:
                    self._icon.icon = self._images.get(state, self._images["idle"])
                self._icon.title = f"Privacy Guard · {self._status_text()}"
            except Exception:
                log.debug("更新托盘图标失败", exc_info=True)

    def notify(self, message: str, title: str = "Privacy Guard") -> None:
        if self._icon is None:
            return
        try:
            self._icon.notify(message, title)
        except Exception:
            log.debug("托盘气泡通知失败", exc_info=True)

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
