from __future__ import annotations

from privacy_guard.calibrate import suggest_threshold


def test_no_samples_keeps_default():
    value, reason = suggest_threshold([], [], 0.40)
    assert value == 0.40
    assert "样本" in reason


def test_disjoint_groups_pick_midpoint():
    owner = [0.62, 0.68, 0.71, 0.75, 0.66]
    other = [0.18, 0.22, 0.25, 0.30, 0.28]
    value, reason = suggest_threshold(owner, other, 0.40)
    assert 0.30 <= value <= 0.55
    assert value == round((0.62 + 0.30) / 2, 2) or abs(value - 0.46) <= 0.03
    assert "中间" in reason


def test_overlapping_groups_keep_default():
    owner = [0.35, 0.40, 0.45]
    other = [0.42, 0.50, 0.55]
    value, reason = suggest_threshold(owner, other, 0.40)
    assert value == 0.40
    assert "重叠" in reason


def test_owner_only_lowers_threshold():
    value, _ = suggest_threshold([0.55, 0.60, 0.70], [], 0.40)
    # 只测本人时把阈值压到本人最低值以下，并封顶 0.45，避免过严
    assert value == 0.45


def test_owner_only_never_below_floor():
    value, _ = suggest_threshold([0.31, 0.33], [], 0.40)
    assert value == 0.30


def test_other_only_raises_threshold():
    value, _ = suggest_threshold([], [0.20, 0.25, 0.30], 0.40)
    assert value == 0.35


def test_threshold_is_bounded():
    value, _ = suggest_threshold([0.95, 0.96], [0.90, 0.91], 0.40)
    assert 0.30 <= value <= 0.55

