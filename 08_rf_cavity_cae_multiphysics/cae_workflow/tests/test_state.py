from __future__ import annotations

from cae_workflow.state import RunStatus, new_run_state


def test_new_run_state_is_created() -> None:
    state = new_run_state(
        "run-1",
        "baseline",
        "config-hash",
        {"java": "source-hash"},
    )
    assert state.status is RunStatus.CREATED
    assert state.stages == {}


def test_integer_metrics_remain_integers() -> None:
    state = new_run_state(
        "run-1",
        "baseline",
        "config-hash",
        {"java": "source-hash"},
    )
    state.metrics = {"iteration": 3, "value": 0.5}
    assert state.metrics["iteration"] == 3
    assert isinstance(state.metrics["iteration"], int)
