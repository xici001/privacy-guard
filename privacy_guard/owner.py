"""主人面部档案：保存 SFace 128 维特征，用余弦相似度判定“是不是主人”。

档案是一个 npz 文件（不启用 pickle），里面有 features 矩阵和 meta JSON。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from .paths import PROFILE_PATH

log = logging.getLogger(__name__)


def _l2norm(vec: np.ndarray) -> np.ndarray:
    vec = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vec))
    if norm < 1e-8:
        return vec
    return vec / norm


@dataclass
class OwnerProfile:
    features: list[np.ndarray] = field(default_factory=list)
    created_at: str = ""
    threshold: float = 0.0
    source: str = "camera"

    # ------------------------------------------------------------------
    def add(self, embedding: np.ndarray, limit: int = 64) -> None:
        vec = _l2norm(embedding)
        self.features.append(vec)
        if len(self.features) > limit:
            del self.features[: len(self.features) - limit]

    @property
    def count(self) -> int:
        return len(self.features)

    def similarity(self, embedding: np.ndarray) -> float:
        """和已登记样本的最大余弦相似度；没有样本时返回 -1。"""
        if not self.features:
            return -1.0
        vec = _l2norm(embedding)
        matrix = np.vstack(self.features)
        sims = matrix @ vec
        return float(np.max(sims))

    def is_owner(self, embedding: np.ndarray, threshold: float) -> bool:
        return self.similarity(embedding) >= threshold

    def pairwise_min(self) -> float:
        """样本之间的最小相似度，用来评估登记质量。"""
        if len(self.features) < 2:
            return 1.0
        matrix = np.vstack(self.features)
        sims = matrix @ matrix.T
        n = len(self.features)
        off = sims[~np.eye(n, dtype=bool)]
        return float(np.min(off)) if off.size else 1.0

    # ------------------------------------------------------------------
    def save(self, path: Path | None = None, threshold: float | None = None) -> Path:
        path = Path(path or PROFILE_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        if threshold is not None:
            self.threshold = float(threshold)
        if not self.created_at:
            self.created_at = datetime.now().astimezone().isoformat(timespec="seconds")
        if not self.features:
            raise ValueError("没有可保存的人脸特征")
        matrix = np.vstack(self.features).astype(np.float32)
        meta = json.dumps(
            {
                "version": 1,
                "created_at": self.created_at,
                "threshold": self.threshold,
                "count": int(matrix.shape[0]),
                "dim": int(matrix.shape[1]),
                "source": self.source,
            },
            ensure_ascii=False,
        )
        tmp = path.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, features=matrix, meta=np.array(meta))
        tmp.replace(path)
        log.info("主人档案已保存：%s（%d 个样本）", path, matrix.shape[0])
        return path

    @classmethod
    def load(cls, path: Path | None = None) -> "OwnerProfile | None":
        path = Path(path or PROFILE_PATH)
        if not path.exists():
            return None
        try:
            with np.load(path, allow_pickle=False) as data:
                matrix = np.asarray(data["features"], dtype=np.float32)
                meta_raw = data["meta"]
                meta = json.loads(str(meta_raw.item() if meta_raw.ndim == 0 else meta_raw))
            if matrix.ndim != 2 or matrix.shape[0] == 0:
                log.warning("主人档案 %s 内容为空", path)
                return None
            profile = cls(
                features=[_l2norm(row) for row in matrix],
                created_at=str(meta.get("created_at", "")),
                threshold=float(meta.get("threshold", 0.0)),
                source=str(meta.get("source", "camera")),
            )
            log.info("已加载主人档案：%d 个样本（%s）", profile.count, profile.created_at or "未知时间")
            return profile
        except Exception:
            log.exception("加载主人档案失败：%s", path)
            return None
