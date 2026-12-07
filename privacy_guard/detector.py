"""人脸检测 + 身份判定 + “是否在看屏幕”估计。

检测用 OpenCV 的 YuNet（轻量、准确、给出 5 个关键点），
识别用 SFace（128 维特征，余弦相似度）。两个模型都在 models/ 目录里。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .config import Config
from .owner import OwnerProfile
from .paths import MODELS_DIR

log = logging.getLogger(__name__)

DETECTOR_MODEL = "face_detection_yunet_2023mar.onnx"
RECOGNIZER_MODEL = "face_recognition_sface_2021dec.onnx"


@dataclass(frozen=True)
class FaceHit:
    """画面中的一张脸。"""

    box: tuple[int, int, int, int]
    score: float
    yaw: float
    attending: bool
    similarity: float | None = None  # 与主人档案的相似度（未登记时为 None）

    @property
    def is_owner(self) -> bool:
        return self.attending and self.similarity is not None

    @property
    def center(self) -> tuple[int, int]:
        x, y, w, h = self.box
        return x + w // 2, y + h // 2


@dataclass(frozen=True)
class Analysis:
    """一次帧分析的结果。"""

    faces: tuple[FaceHit, ...] = ()
    attending: int = 0
    owner_present: bool = False
    stranger_count: int = 0
    peek: bool = False
    reason: str = ""

    @property
    def face_count(self) -> int:
        return len(self.faces)


def yaw_proxy(landmarks: np.ndarray) -> float:
    """用鼻尖相对两眼中点的水平偏移估计头部左右转动，归一化到眼距。

    0 表示正对镜头，正值表示头转向左（画面右侧），绝对值越大偏离越多。
    """
    lm = np.asarray(landmarks, dtype=np.float32).reshape(5, 2)
    right_eye, left_eye, nose = lm[0], lm[1], lm[2]
    eye_mid_x = (right_eye[0] + left_eye[0]) / 2.0
    eye_dist = abs(float(left_eye[0] - right_eye[0]))
    if eye_dist < 1.0:
        return 0.0
    return float((nose[0] - eye_mid_x) / eye_dist)


class ModelError(RuntimeError):
    pass


def decide_peek(
    *,
    has_owner: bool,
    face_total: int,
    attending: int,
    owner_present: bool,
    attending_strangers: int,
    any_strangers: int,
    alert_without_owner: bool = False,
) -> tuple[bool, str]:
    """纯判定函数（便于单元测试）：根据统计量给出 (是否偷窥, 原因)。

    - 有主人档案：
        1) 有人正对屏幕且不是主人 -> 偷窥（陌生人独自坐在电脑前）；
        2) 画面里 ≥2 张脸且其中有陌生人 -> 偷窥（斜着眼看屏幕的旁观者）；
        3) 其余（例如主人只是转头）-> 安全。
    - 无主人档案：仅当 ≥2 张脸正对屏幕（或显式开启单人告警）才提醒。
    """
    if has_owner:
        if attending_strangers > 0:
            if owner_present:
                return True, f"主人与陌生人同框（{attending_strangers} 张陌生面孔正对屏幕）"
            return True, f"检测到未登记面孔（{attending_strangers} 张正对屏幕）"
        if face_total >= 2 and any_strangers > 0:
            return True, f"画面中出现其他人（{any_strangers} 张陌生面孔）"
        return False, "仅检测到主人" if owner_present else "画面中无人"

    if attending >= 2 or (alert_without_owner and attending >= 1):
        return True, f"未登记主人，检测到 {attending} 张正对屏幕的面孔"
    return False, "未登记主人（仅多人时提醒）"


class FaceEngine:
    """封装 YuNet + SFace，线程内复用。

    为了和 ComfyUI / 大模型共存，检测前会把画面缩到短边 ``detector_input_px``（默认 320），
    在 320 宽度上算人脸坐标再按比例映射回原图，CPU 与内存占用约为原来的一半。
    """

    def __init__(self, cfg: Config, model_dir: Path | None = None):
        model_dir = Path(model_dir or MODELS_DIR)
        det_path = model_dir / DETECTOR_MODEL
        rec_path = model_dir / RECOGNIZER_MODEL
        for path in (det_path, rec_path):
            if not path.exists():
                raise ModelError(f"缺少模型文件：{path}")
        # YuNet 的输入尺寸每帧会重新设置，这里先给一个占位值
        self._detector = cv2.FaceDetectorYN_create(str(det_path), "", (320, 320), 0.6, 0.3, 5000)
        self._recognizer = cv2.FaceRecognizerSF_create(str(rec_path), "")
        self._input_size: tuple[int, int] | None = None
        self.cfg = cfg
        self._silence_opencv_log()

    @staticmethod
    def _silence_opencv_log() -> None:
        try:
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except Exception:
            pass

    def _prepare_input(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, float]:
        """按配置缩小检测输入，返回 (图像, 缩放系数)。系数用于把坐标映射回原图。"""
        h, w = frame_bgr.shape[:2]
        target = int(self.cfg.detector_input_px)
        short = min(h, w)
        if target <= 0 or short <= target:
            return frame_bgr, 1.0
        scale = target / float(short)
        new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        return cv2.resize(frame_bgr, new_size, interpolation=cv2.INTER_AREA), scale

    # ------------------------------------------------------------------
    def detect(self, frame_bgr: np.ndarray) -> list[tuple[np.ndarray, FaceHit]]:
        """返回 (YuNet 原始行, FaceHit) 列表，只保留尺寸/置信度达标的。

        坐标统一换算回传入 frame 的原始尺寸，调用方无需关心缩放。
        """
        small, scale = self._prepare_input(frame_bgr)
        h, w = small.shape[:2]
        size = (w, h)
        if self._input_size != size:
            self._detector.setInputSize(size)
            self._input_size = size
        _, faces = self._detector.detect(small)
        if faces is None:
            return []

        inv = 1.0 / scale if scale > 0 else 1.0
        results: list[tuple[np.ndarray, FaceHit]] = []
        cfg = self.cfg
        for row in faces:
            score = float(row[-1])
            if score < cfg.face_score:
                continue
            # 置信度与关键点按比例还原，后续 embedding 直接吃原图
            orig = np.array(row, dtype=np.float32, copy=True)
            orig[0:4] *= inv
            orig[4:14] *= inv
            x, y, fw, fh = (int(round(float(v))) for v in orig[:4])
            if fw < cfg.min_face_px or fh < cfg.min_face_px:
                continue
            landmarks = orig[4:14].reshape(5, 2)
            yaw = yaw_proxy(landmarks)
            attending = abs(yaw) <= cfg.attending_yaw
            hit = FaceHit(box=(x, y, fw, fh), score=score, yaw=yaw, attending=attending)
            results.append((orig, hit))
        return results

    def embedding(self, frame_bgr: np.ndarray, row: np.ndarray) -> np.ndarray:
        aligned = self._recognizer.alignCrop(frame_bgr, row)
        feat = self._recognizer.feature(aligned)
        return np.asarray(feat, dtype=np.float32).reshape(-1)

    def analyze(self, frame_bgr: np.ndarray, owner: OwnerProfile | None, threshold: float) -> Analysis:
        """完整分析：检测 -> 身份 -> 注意力 -> 是否偷窥。

        判定策略（隐私优先，同时尽量避免把“主人扭头”误判成陌生人）：
        - 有人正对屏幕且不是主人：立刻算偷窥（独自坐在电脑前的陌生人）；
        - 画面里同时出现 2 张及以上人脸，且其中有不是主人的：也算偷窥
          （站在旁边斜着眼看屏幕的人，头部可能并非正对镜头）；
        - 只有 1 张脸、又没正对屏幕：不算偷窥（多半是主人转头/路过）。
        """
        cfg = self.cfg
        detected = self.detect(frame_bgr)
        has_owner = owner is not None and owner.count > 0
        owner_present = False
        attending = 0
        attending_strangers = 0
        any_strangers = 0
        hits: list[FaceHit] = []

        for row, hit in detected:
            if hit.attending:
                attending += 1
            sim: float | None = None
            if has_owner:
                try:
                    sim = owner.similarity(self.embedding(frame_bgr, row))
                except Exception:
                    log.warning("提取人脸特征失败", exc_info=True)
                else:
                    if sim >= threshold:
                        owner_present = True
                    else:
                        any_strangers += 1
                        if hit.attending:
                            attending_strangers += 1
            hits.append(
                FaceHit(box=hit.box, score=hit.score, yaw=hit.yaw, attending=hit.attending, similarity=sim)
            )

        face_total = len(detected)
        peek, reason = decide_peek(
            has_owner=has_owner,
            face_total=face_total,
            attending=attending,
            owner_present=owner_present,
            attending_strangers=attending_strangers,
            any_strangers=any_strangers,
            alert_without_owner=cfg.alert_without_owner,
        )

        return Analysis(
            faces=tuple(hits),
            attending=attending,
            owner_present=owner_present,
            stranger_count=any_strangers,
            peek=peek,
            reason=reason,
        )

    # ------------------------------------------------------------------
    def draw_debug(self, frame_bgr: np.ndarray, analysis: Analysis) -> np.ndarray:
        """给预览窗口画检测框。"""
        out = frame_bgr.copy()
        for face in analysis.faces:
            x, y, w, h = face.box
            if face.similarity is None:
                color = (0, 200, 0) if face.attending else (130, 130, 130)
            else:
                color = (0, 200, 0) if face.similarity >= self.cfg.owner_threshold else (0, 0, 255)
            cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
            label = f"{face.score:.2f}"
            if face.similarity is not None:
                label += f" sim={face.similarity:.2f}"
            cv2.putText(out, label, (x, max(14, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
        status = "PEEK" if analysis.peek else "safe"
        cv2.putText(out, f"{status} faces={analysis.face_count}", (8, out.shape[0] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 220, 0), 1, cv2.LINE_AA)
        return out
