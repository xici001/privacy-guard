from __future__ import annotations

import time

from privacy_guard.config import Config
from privacy_guard.verify import RESULT_CANCEL, RESULT_OWNER, OwnerVerifyDialog


def test_verify_passes_when_similarity_is_high(root):
    cfg = Config(owner_threshold=0.40)
    start = time.monotonic()
    result = OwnerVerifyDialog.ask(root, cfg, lambda: 0.82, timeout=2.0)
    assert result == RESULT_OWNER
    assert time.monotonic() - start < 1.5


def test_verify_times_out_for_stranger(root):
    cfg = Config(owner_threshold=0.40)
    start = time.monotonic()
    result = OwnerVerifyDialog.ask(root, cfg, lambda: 0.12, timeout=0.4)
    assert result == RESULT_CANCEL
    assert time.monotonic() - start >= 0.35


def test_verify_handles_missing_face(root):
    cfg = Config(owner_threshold=0.40)
    result = OwnerVerifyDialog.ask(root, cfg, lambda: -1.0, timeout=0.3)
    assert result == RESULT_CANCEL
