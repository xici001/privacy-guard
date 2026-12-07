"""无界面回放：用视频或图片目录验证判定逻辑，以及用照片登记主人。"""

from __future__ import annotations

import logging
from pathlib import Path

import cv2

from .config import Config
from .detector import FaceEngine
from .monitor import PeekState
from .owner import OwnerProfile
from .paths import MODELS_DIR, PROFILE_PATH

log = logging.getLogger(__name__)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _image_files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES and p.is_file())


def run_demo(cfg: Config, source: Path) -> int:
    """把素材当成摄像头画面逐帧分析，打印告警/解除时间点。"""
    source = Path(source)
    engine = FaceEngine(cfg, MODELS_DIR)
    owner = OwnerProfile.load(PROFILE_PATH)
    if owner is not None:
        print(f"使用已登记的主人档案：{owner.count} 个样本")
    else:
        print("没有主人档案：仅当画面里出现 2 张及以上正对面孔时才会告警")

    clock = FakeClock()
    state = PeekState(cfg, clock=clock)
    step = 0.1
    actions: list[str] = []
    frames = 0

    def handle(frame, label: str) -> None:
        nonlocal frames
        frames += 1
        analysis = engine.analyze(frame, owner, cfg.owner_threshold)
        clock.t += step
        action = state.update(analysis.peek)
        if action == "alert":
            actions.append("alert")
            print(f"[{label} t={clock.t:5.1f}s] ALERT  {analysis.reason}")
        elif action == "clear":
            actions.append("clear")
            print(f"[{label} t={clock.t:5.1f}s] CLEAR  {analysis.reason}")
        elif analysis.peek:
            print(f"[{label} t={clock.t:5.1f}s] peek   {analysis.reason}")

    if source.is_dir():
        files = _image_files(source)
        if not files:
            print(f"目录里没有图片：{source}")
            return 2
        for path in files:
            image = cv2.imread(str(path))
            if image is None:
                print(f"跳过无法读取的图片：{path}")
                continue
            for _ in range(5):  # 每张图当作 0.5 秒
                handle(image, path.name)
    else:
        cap = cv2.VideoCapture(str(source))
        if not cap.isOpened():
            print(f"无法打开视频：{source}")
            return 2
        fps = cap.get(cv2.CAP_PROP_FPS) or 10.0
        step = 1.0 / max(1.0, min(30.0, fps))
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            handle(frame, f"帧{frames}")
        cap.release()

    print(f"\n共分析 {frames} 帧，告警 {actions.count('alert')} 次，解除 {actions.count('clear')} 次")
    return 0


def enroll_from_images(cfg: Config, directory: Path, profile_path: Path = PROFILE_PATH) -> int:
    """用照片登记主人（离线建档，适合没有摄像头时测试）。"""
    directory = Path(directory)
    files = _image_files(directory)
    if not files:
        print(f"目录里没有图片：{directory}")
        return 2
    engine = FaceEngine(cfg, MODELS_DIR)
    profile = OwnerProfile(source="images")
    for path in files:
        image = cv2.imread(str(path))
        if image is None:
            print(f"跳过无法读取的图片：{path}")
            continue
        detected = engine.detect(image)
        if not detected:
            print(f"未检测到人脸：{path.name}")
            continue
        row, hit = max(detected, key=lambda item: item[1].box[2] * item[1].box[3])
        profile.add(engine.embedding(image, row))
        print(f"已采集：{path.name}（{hit.box[2]}x{hit.box[3]}，置信度 {hit.score:.2f}）")
    if profile.count == 0:
        print("没有采到有效样本，登记失败")
        return 1
    profile.save(profile_path, threshold=cfg.owner_threshold)
    quality = profile.pairwise_min()
    print(f"\n完成：{profile.count} 个样本 -> {profile_path}")
    print(f"样本间最小余弦相似度：{quality:.3f}（越接近 1 说明各照片越一致）")
    return 0
