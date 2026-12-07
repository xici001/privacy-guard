"""开发用：把遮罩渲染到一个 900x600 的小窗口里，截图保存，方便检查视觉效果。

不会覆盖整个桌面，也不会写入正式配置。
"""

from __future__ import annotations

import sys
import time
import tkinter as tk
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from privacy_guard import overlay as overlay_module  # noqa: E402
from privacy_guard.config import Config  # noqa: E402
from privacy_guard.winutil import make_dpi_aware  # noqa: E402

RECT = (40, 40, 1400, 820)


def main() -> int:
    make_dpi_aware()
    root = tk.Tk()
    root.withdraw()

    overlay_module.virtual_screen = lambda: RECT  # type: ignore[assignment]
    overlay_module.primary_screen = lambda: (RECT[2], RECT[3])  # type: ignore[assignment]
    overlay_module.BlurOverlay._exclude_from_capture = lambda self, win: False  # type: ignore[assignment]

    cfg = Config(overlay_dim=0.45, overlay_blur_scale=0.12)
    overlay = overlay_module.BlurOverlay(root, cfg, on_dismiss=lambda: None)
    overlay.show("主人与陌生人同框（1 张陌生面孔）")

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        root.update()
        time.sleep(0.02)

    import mss

    out = ROOT / "docs" / "overlay_preview.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    with mss.MSS() as sct:
        raw = sct.grab({"left": RECT[0], "top": RECT[1], "width": RECT[2], "height": RECT[3]})
        image = np.asarray(raw)[:, :, :3]
    cv2.imwrite(str(out), image)
    print("saved", out)

    overlay.hide()
    root.destroy()
    return 0


if __name__ == "__main__":
    sys.exit(main())

