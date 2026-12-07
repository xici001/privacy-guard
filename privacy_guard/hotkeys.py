"""全局热键：Ctrl+Alt+P 暂停/恢复，Ctrl+Alt+U 解除遮挡。"""

from __future__ import annotations

import logging
from typing import Callable

from pynput import keyboard

log = logging.getLogger(__name__)


class Hotkeys:
    def __init__(self) -> None:
        self._listener: keyboard.GlobalHotKeys | None = None

    def start(self, mapping: dict[str, Callable[[], None]]) -> bool:
        if not mapping:
            return False
        try:
            self._listener = keyboard.GlobalHotKeys(mapping)
            self._listener.daemon = True
            self._listener.start()
            log.info("热键已注册：%s", ", ".join(mapping))
            return True
        except Exception:
            log.exception("注册全局热键失败，可继续用托盘菜单操作")
            self._listener = None
            return False

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
