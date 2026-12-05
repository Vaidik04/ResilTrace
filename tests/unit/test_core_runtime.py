"""Unit tests for SeededScheduler, TimelineRecorder, and CleanupStack."""

from resiltrace.core.context import CleanupStack
from resiltrace.core.events import TimelineRecorder
from resiltrace.core.scheduler import SeededScheduler


def test_seeded_scheduler_is_deterministic() -> None:
    s1 = SeededScheduler(seed=1042).build_intermittent_schedule(
        6.0, min_phase_ms=500, max_phase_ms=1500
    )
    s2 = SeededScheduler(seed=1042).build_intermittent_schedule(
        6.0, min_phase_ms=500, max_phase_ms=1500
    )
    s3 = SeededScheduler(seed=9999).build_intermittent_schedule(
        6.0, min_phase_ms=500, max_phase_ms=1500
    )

    assert s1 == s2
    assert len(s1) >= 3
    assert s1[0].offset_ms == 0
    assert s1[0].target_state == "offline"
    assert s1 != s3


def test_cleanup_stack_runs_lifo_and_continues_after_error() -> None:
    timeline = TimelineRecorder()
    stack = CleanupStack(timeline=timeline)
    order: list[str] = []

    stack.push("first", lambda: order.append("first"), lambda: True)

    def broken_restore() -> None:
        order.append("second-boom")
        raise RuntimeError("simulated adb drop")

    stack.push("second", broken_restore)
    stack.push("third", lambda: order.append("third"), lambda: True)

    summary = stack.run_all()
    assert order == ["third", "second-boom", "first"]
    assert summary.verified is False
    assert len(summary.errors) == 1
    assert "second" in summary.errors[0]
    assert len(stack) == 0


def test_cleanup_stack_detects_failed_verification() -> None:
    stack = CleanupStack()
    stack.push("net:offline", lambda: None, lambda: False)

    summary = stack.run_all()
    assert summary.verified is False
    assert len(summary.errors) == 1
    assert "verification returned false" in summary.errors[0]
