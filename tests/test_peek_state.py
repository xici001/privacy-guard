from __future__ import annotations

from privacy_guard.config import Config
from privacy_guard.monitor import PeekState


class FakeClock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def make_state(**overrides) -> tuple[PeekState, FakeClock]:
    params = dict(
        trigger_seconds=0.4,
        clear_seconds=2.5,
        cooldown_seconds=5.0,
        auto_clear=True,
    )
    params.update(overrides)
    cfg = Config(**params)
    clock = FakeClock()
    return PeekState(cfg, clock=clock), clock


def test_needs_sustained_peek_before_alert():
    state, clock = make_state()
    assert state.update(True) is None
    clock.advance(0.2)
    assert state.update(True) is None
    clock.advance(0.25)
    assert state.update(True) == "alert"


def test_brief_glance_does_not_alert():
    state, clock = make_state()
    assert state.update(True) is None
    clock.advance(0.2)
    assert state.update(False) is None
    clock.advance(0.5)
    assert state.update(False) is None


def test_alert_holds_while_peek_continues():
    state, clock = make_state()
    state.update(True)
    clock.advance(0.5)
    assert state.update(True) == "alert"
    for _ in range(10):
        clock.advance(1.0)
        assert state.update(True) is None


def test_auto_clear_after_safe_period():
    state, clock = make_state()
    state.update(True)
    clock.advance(0.5)
    assert state.update(True) == "alert"
    assert state.update(False) is None
    clock.advance(2.0)
    assert state.update(False) is None
    clock.advance(0.6)
    assert state.update(False) == "clear"
    # 解除后进入冷却期
    assert state.state == PeekState.COOLDOWN
    clock.advance(1.0)
    assert state.update(True) is None


def test_manual_dismiss_starts_cooldown():
    state, clock = make_state()
    state.update(True)
    clock.advance(0.5)
    assert state.update(True) == "alert"
    assert state.dismiss() is True
    assert state.state == PeekState.COOLDOWN
    clock.advance(4.9)
    assert state.update(True) is None, "冷却期内保持静默"
    clock.advance(0.2)
    # 冷却结束后需要重新累计持续时间
    assert state.update(True) is None
    clock.advance(0.5)
    assert state.update(True) == "alert"


def test_dismiss_without_alert_is_noop():
    state, _clock = make_state()
    assert state.dismiss() is False


def test_auto_clear_disabled_keeps_alert():
    state, clock = make_state(auto_clear=False)
    state.update(True)
    clock.advance(0.5)
    assert state.update(True) == "alert"
    for _ in range(20):
        clock.advance(1.0)
        assert state.update(False) is None
    assert state.dismiss() is True
