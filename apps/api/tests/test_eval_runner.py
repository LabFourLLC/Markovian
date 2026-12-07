from __future__ import annotations

from control_center.scripts.eval_runner import discover_tasks, run_evals, summarize


def test_eval_harness_discovers_all_categories() -> None:
    tasks = discover_tasks()
    assert {task.task_id for task in tasks} == {
        "python-bugfix",
        "python-feature",
        "experiment-spec",
    }
    assert {task.category for task in tasks} == {"bugfix", "feature", "experiment"}


def test_eval_harness_self_test_runs_hidden_acceptance_tests() -> None:
    report = run_evals(self_test=True)
    assert report["mode"] == "self_test"
    assert report["metrics"]["total"] == 3
    assert report["metrics"]["passed"] == 3
    assert report["metrics"]["success_rate"] == 1.0
    assert all(result["test_exit_code"] == 0 for result in report["results"])


def test_eval_summary_only_computes_cost_when_all_successes_have_costs() -> None:
    results = [
        {"success": True, "duration_seconds": 1.0, "cost_usd": 0.25},
        {"success": True, "duration_seconds": 2.0},
    ]
    summary = summarize(results)
    assert summary["passed"] == 2
    assert summary["cost_per_accepted_result_usd"] is None

    results[1]["cost_usd"] = 0.75
    results[1]["pr_accepted"] = True
    results[0]["pr_accepted"] = False
    summary = summarize(results)
    assert summary["cost_per_accepted_result_usd"] == 0.5
    assert summary["pr_acceptance_rate"] == 0.5
