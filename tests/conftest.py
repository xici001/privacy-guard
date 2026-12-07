"""公共测试夹具：真实人脸图片、人脸引擎、临时配置。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from privacy_guard.config import Config  # noqa: E402
from privacy_guard.detector import FaceEngine  # noqa: E402
from privacy_guard.paths import MODELS_DIR  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
OBAMA = DATA / "Barack_Obama.jpg"
MERKEL = DATA / "Angela_Merkel.jpg"


@pytest.fixture()
def root():
    """一个隐藏的 Tk 根窗口；没有图形会话时跳过。"""
    tk = pytest.importorskip("tkinter")
    try:
        window = tk.Tk()
    except tk.TclError:
        pytest.skip("无图形会话")
    window.withdraw()
    yield window
    try:
        window.destroy()
    except Exception:
        pass


@pytest.fixture(scope="session")
def cfg() -> Config:
    return Config()


@pytest.fixture(scope="session")
def engine(cfg: Config) -> FaceEngine:
    return FaceEngine(cfg, MODELS_DIR)


@pytest.fixture(scope="session")
def owner_of_obama(engine: FaceEngine):
    """用奥巴马的照片建一个“主人档案”，代表同一个人。"""
    import cv2

    from privacy_guard.owner import OwnerProfile

    image = cv2.imread(str(OBAMA))
    detected = engine.detect(image)
    assert detected, "测试图片里应能检测到人脸"
    row, _hit = max(detected, key=lambda item: item[1].box[2] * item[1].box[3])
    profile = OwnerProfile(source="test")
    profile.add(engine.embedding(image, row))
    # 再补一张轻微增亮的同图，模拟不同光照下的样本
    brighter = cv2.convertScaleAbs(image, alpha=1.1, beta=8)
    detected2 = engine.detect(brighter)
    if detected2:
        row2, _ = max(detected2, key=lambda item: item[1].box[2] * item[1].box[3])
        profile.add(engine.embedding(brighter, row2))
    return profile
