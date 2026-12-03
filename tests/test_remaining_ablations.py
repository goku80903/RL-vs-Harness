from unittest.mock import Mock, patch

from modal_rl import remaining_ablations as ab


def test_previous_spend_retains_old_prompt_allowance():
    legacy = {"cost_anchor": 375.25, "waves": {
        "skills": {"reserved_usd": 49.65},
        "prompt": {"started": 0, "stop": 3000},
    }}
    assert abs(ab.previous_spend(legacy, 4000) - 484.90) < 1e-6


def test_fully_saved_wave_does_not_launch_again():
    journal = {"project_cap": 650, "cost_anchor": 485, "jobs": {}}
    with (patch.object(ab.ev, "volume"), patch.object(ab, "evaluate") as worker,
          patch.object(ab, "saved_shard", return_value={"issue": 1})):
        assert ab.run_group("final", ["issue"], ("prompt",), journal, Mock()) is None
        worker.spawn.assert_not_called()


def test_budget_stops_only_running_calls():
    group = ("memory",)
    key = ab.job_key(ab.ev.jobs(group)[0])
    journal = {"project_cap": 650, "cost_anchor": 609, "jobs": {
        key: [{"id": "live", "started": 0}],
    }}
    call = Mock()
    call.get.side_effect = TimeoutError
    with (patch.object(ab.ev, "volume"), patch.object(ab.time, "time", return_value=1000),
          patch.object(ab.modal.FunctionCall, "from_id", return_value=call),
          patch.object(ab, "evaluate") as worker, patch.object(ab, "saved_shard", return_value=None)):
        assert ab.run_group("final", ["issue"], group, journal, Mock()) == "Stopped at project spending limit"
        call.cancel.assert_called_once_with(terminate_containers=True)
        worker.spawn.assert_not_called()
