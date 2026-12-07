"""打开摄像头的小封装（Windows 上优先 DirectShow）。"""

from __future__ import annotations

import logging

import cv2

log = logging.getLogger(__name__)


def open_camera(index: int, width: int = 640, height: int = 480, fps: float = 12.0) -> cv2.VideoCapture | None:
    """尝试多个后端打开摄像头，成功时返回已经能读到帧的 VideoCapture。"""
    for backend, name in ((cv2.CAP_DSHOW, "DirectShow"), (0, "默认后端")):
        cap = None
        try:
            cap = cv2.VideoCapture(int(index), backend)
        except Exception:
            log.exception("打开摄像头 %s 失败（%s）", index, name)
            continue
        if cap is not None and cap.isOpened():
            try:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                cap.set(cv2.CAP_PROP_FPS, fps)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass
            ok, frame = cap.read()
            if ok and frame is not None and frame.size > 0:
                log.info("摄像头 %s 已打开（%s，%dx%d）", index, name, frame.shape[1], frame.shape[0])
                return cap
            log.warning("摄像头 %s 打开后读不到画面（%s）", index, name)
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
    return None
