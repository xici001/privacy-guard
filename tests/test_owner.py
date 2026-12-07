from __future__ import annotations

from pathlib import Path

import numpy as np

from privacy_guard.owner import OwnerProfile


def _rand(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.normal(size=128).astype(np.float32)


def test_similarity_self_is_max():
    profile = OwnerProfile()
    vec = _rand(1)
    profile.add(vec)
    assert profile.similarity(vec) > 0.999
    assert profile.similarity(vec * 3.0) > 0.999  # 归一化后仍然相同


def test_different_people_score_low():
    profile = OwnerProfile()
    profile.add(_rand(1))
    assert profile.similarity(_rand(2)) < 0.5


def test_threshold_decision():
    profile = OwnerProfile()
    profile.add(_rand(3))
    assert profile.is_owner(_rand(3), threshold=0.4)
    assert not profile.is_owner(_rand(4), threshold=0.4)


def test_empty_profile_returns_negative():
    assert OwnerProfile().similarity(_rand(5)) == -1.0


def test_pairwise_quality():
    profile = OwnerProfile()
    profile.add(_rand(7))
    profile.add(_rand(7))
    assert profile.pairwise_min() > 0.999
    profile.add(_rand(8))
    assert profile.pairwise_min() < 0.9


def test_save_and_load(tmp_path: Path):
    path = tmp_path / "owner.npz"
    profile = OwnerProfile(created_at="2026-01-01T00:00:00+08:00", source="test")
    profile.add(_rand(11))
    profile.add(_rand(12))
    profile.save(path, threshold=0.42)
    assert path.exists()

    loaded = OwnerProfile.load(path)
    assert loaded is not None
    assert loaded.count == 2
    assert abs(loaded.threshold - 0.42) < 1e-6
    assert loaded.source == "test"
    # 加载后仍然可以正常比对
    assert loaded.similarity(_rand(11)) > 0.999


def test_load_missing_returns_none(tmp_path: Path):
    assert OwnerProfile.load(tmp_path / "none.npz") is None
