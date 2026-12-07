"""项目内固定路径。

源码运行时：配置/日志/档案在项目根目录，模型在 models/。
打包成 exe 后：配置/日志/档案在 exe 所在目录（便携），模型从打包内部目录读取。
可用环境变量 PRIVACY_GUARD_HOME 覆盖可写目录（测试时会用到）。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _app_dir() -> Path:
    """可写目录：exe 旁边，或源码项目根目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _bundle_dir() -> Path:
    """只读资源目录：PyInstaller 解包目录，或源码项目根目录。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def home_dir() -> Path:
    override = os.environ.get("PRIVACY_GUARD_HOME")
    if override:
        return Path(override).expanduser().resolve()
    return _app_dir()


HOME = home_dir()
MODELS_DIR = _bundle_dir() / "models"
ASSETS_DIR = _bundle_dir() / "assets"
CONFIG_PATH = HOME / "config.json"
PROFILE_PATH = HOME / "owner_profile.npz"
LOG_DIR = HOME / "logs"
LOG_PATH = LOG_DIR / "privacy_guard.log"
CHECK_REPORT = HOME / "check_report.txt"
RUN_SCRIPT = HOME / "run.pyw"


def ensure_dirs() -> None:
    """创建运行期需要的目录（幂等）。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
