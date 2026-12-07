from __future__ import annotations

import numpy as np

from conftest import MERKEL, OBAMA
from privacy_guard.detector import decide_peek


def test_decide_peek_owner_alone_is_safe():
    peek, reason = decide_peek(
        has_owner=True, face_total=1, attending=1, owner_present=True,
        attending_strangers=0, any_strangers=0,
    )
    assert not peek
    assert "主人" in reason


def test_decide_peek_unknown_person_facing_screen():
    peek, _reason = decide_peek(
        has_owner=True, face_total=1, attending=1, owner_present=False,
        attending_strangers=1, any_strangers=1,
    )
    assert peek


def test_decide_peek_owner_and_peeker():
    peek, reason = decide_peek(
        has_owner=True, face_total=2, attending=2, owner_present=True,
        attending_strangers=1, any_strangers=1,
    )
    assert peek
    assert "同框" in reason


def test_decide_peek_side_peeker_in_group():
    """旁边的人斜着眼看（未正对镜头），但画面里有两张脸，也应提醒。"""
    peek, reason = decide_peek(
        has_owner=True, face_total=2, attending=1, owner_present=True,
        attending_strangers=0, any_strangers=1,
    )
    assert peek
    assert "其他人" in reason


def test_decide_peek_owner_turned_head_single_face_is_safe():
    """只有一张脸、又没正对屏幕：即使相似度掉到阈值以下也不报警。"""
    peek, _reason = decide_peek(
        has_owner=True, face_total=1, attending=0, owner_present=False,
        attending_strangers=0, any_strangers=1,
    )
    assert not peek


def test_decide_peek_without_owner_rules():
    assert not decide_peek(
        has_owner=False, face_total=1, attending=1, owner_present=False,
        attending_strangers=0, any_strangers=0,
    )[0]
    assert decide_peek(
        has_owner=False, face_total=2, attending=2, owner_present=False,
        attending_strangers=0, any_strangers=0,
    )[0]
    assert decide_peek(
        has_owner=False, face_total=1, attending=1, owner_present=False,
        attending_strangers=0, any_strangers=0, alert_without_owner=True,
    )[0]



def test_yaw_proxy_frontal_is_zero():
    from privacy_guard.detector import yaw_proxy

    # right eye, left eye, nose, mouth corners
    landmarks = np.array(
        [[30.0, 40.0], [70.0, 40.0], [50.0, 60.0], [38.0, 78.0], [62.0, 78.0]], dtype=np.float32
    )
    assert abs(yaw_proxy(landmarks)) < 1e-6


def test_yaw_proxy_detects_turn():
    from privacy_guard.detector import yaw_proxy

    turned = np.array(
        [[30.0, 40.0], [70.0, 40.0], [85.0, 60.0], [38.0, 78.0], [62.0, 78.0]], dtype=np.float32
    )
    assert yaw_proxy(turned) > 0.7


def test_detects_face_in_photo(engine):
    import cv2

    image = cv2.imread(str(OBAMA))
    assert image is not None
    detected = engine.detect(image)
    assert len(detected) == 1
    _row, hit = detected[0]
    assert hit.attending, "正面证件照应当被视为正对屏幕"
    assert hit.score > 0.8
    assert hit.box[2] > 50


def test_owner_alone_is_safe(engine, owner_of_obama):
    import cv2

    image = cv2.imread(str(OBAMA))
    analysis = engine.analyze(image, owner_of_obama, threshold=0.4)
    assert analysis.face_count == 1
    assert analysis.owner_present
    assert analysis.stranger_count == 0
    assert not analysis.peek


def test_stranger_triggers_peek(engine, owner_of_obama):
    import cv2

    image = cv2.imread(str(MERKEL))
    analysis = engine.analyze(image, owner_of_obama, threshold=0.4)
    assert analysis.face_count == 1
    assert not analysis.owner_present
    assert analysis.stranger_count == 1
    assert analysis.peek
    assert "未登记" in analysis.reason


def test_without_owner_single_face_is_safe(engine):
    import cv2

    image = cv2.imread(str(MERKEL))
    analysis = engine.analyze(image, None, threshold=0.4)
    assert analysis.face_count == 1
    assert not analysis.peek, "没有主人档案时，单人不应误报"


def test_without_owner_two_faces_triggers(engine):
    """把两张脸并排拼成一张图，模拟两个人同时出现在镜头里。"""
    import cv2

    a = cv2.resize(cv2.imread(str(OBAMA)), (640, 480))
    b = cv2.resize(cv2.imread(str(MERKEL)), (640, 480))
    canvas = np.hstack([a, b])
    cfg = engine.cfg
    cfg.min_face_px = 70
    analysis = engine.analyze(canvas, None, threshold=0.4)
    assert analysis.attending >= 2
    assert analysis.peek


def test_draw_debug_returns_image(engine, owner_of_obama):
    import cv2

    image = cv2.imread(str(OBAMA))
    analysis = engine.analyze(image, owner_of_obama, threshold=0.4)
    out = engine.draw_debug(image, analysis)
    assert out.shape == image.shape
