"""无控制台启动入口（供 run.bat / 开机自启使用）。"""

from __future__ import annotations

import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# pythonw / 打包后的窗口程序没有控制台，避免 print 因 stdout=None 出错
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _run() -> int:
    from privacy_guard.__main__ import main

    return main()


if __name__ == "__main__":
    try:
        sys.exit(_run())
    except SystemExit:
        raise
    except BaseException:
        logging.getLogger("privacy_guard").exception("启动失败")
        raise
