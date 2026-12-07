"""开发用：打开设置窗口 1 秒并截图，检查布局（不会保存任何配置）。"""

from __future__ import annotations

import sys
import time
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from privacy_guard.config import Config  # noqa: E402
from privacy_guard.settings import SettingsWindow  # noqa: E402
from privacy_guard.winutil import make_dpi_aware  # noqa: E402


def main() -> int:
    make_dpi_aware()
    root = tk.Tk()
    root.withdraw()
    window = SettingsWindow(root, Config(), ROOT / "config.preview.json", on_saved=lambda: None)
    window.win.attributes("-topmost", True)
    window.win.update_idletasks()
    root.update()
    time.sleep(0.3)
    root.update()

    x = window.win.winfo_rootx()
    y = window.win.winfo_rooty()
    w = window.win.winfo_width()
    h = window.win.winfo_height()

    import mss
    import numpy as np
    import cv2

    with mss.MSS() as sct:
        raw = sct.grab({"left": x, "top": y, "width": w, "height": h})
        image = np.asarray(raw)[:, :, :3]
    out = ROOT / "docs" / "settings_preview.png"
    cv2.imwrite(str(out), image)
    print("saved", out, image.shape)
    window.close()
    root.destroy()
    return 0


if __name__ == "__main__":
    sys.exit(main())
