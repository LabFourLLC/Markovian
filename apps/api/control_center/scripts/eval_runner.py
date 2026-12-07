from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
TASKS_ROOT = REPOSITORY_ROOT / "evals" / "tasks"


@dataclass(frozen=True, slots=True)
class EvalTask:
    task_id: str
    category: str
    description: str
    prompt: str
    test_command: list[str]
    timeout_seconds: int
    directory: Path

    @classmethod
    def load(cls, directory: Path) -> EvalTask:
        payload = json.loads((directory / "task.json").read_text())
        return cls(
            task_id=str(payload["id"]),
            category=str(payload["category"]),
            description=str(payload["description"]),
            prompt=str(payload["prompt"]),
            test_command=[str(part) for part in payload["test_command"]],
            timeout_seconds=int(payload.get("timeout_seconds", 300)),
            directory=directory,
        )


def discover_tasks(selected: list[str] | None = None) -> list[EvalTask]:
    tasks = [
        EvalTask.load(directory)
        for directory in sorted(TASKS_ROOT.iterdir())
        if directory.is_dir() and (directory / "task.json").is_file()
    ]
    if selected:
        wanted = set(selected)
        tasks = [task for task in tasks if task.task_id in wanted]
        missing = wanted - {task.task_id for task in tasks}
        if missing:
            raise ValueError(f"Unknown eval task(s): {', '.join(sorted(missing))}")
    return tasks


def reference_solve(task: EvalTask, workspace: Path) -> None:
    """Deterministic solver used only to test the evaluation harness itself."""
    if task.task_id == "python-bugfix":
        (workspace / "calculator.py").write_text(
            "def average(values):\n"
            "    items = list(values)\n"
            "    if not items:\n"
            "        return 0.0\n"
            "    return sum(items) / len(items)\n"
        )
        return
    if task.task_id == "python-feature":
        (workspace / "textutils.py").write_text(
            "import re\n\n\n"
            "def slugify(text):\n"
            "    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')\n"
        )
        return
    if task.task_id == "experiment-spec":
        (workspace / "experiment.json").write_text(
            json.dumps(
                {
                    "name": "CPU smoke experiment",
                    "source": {
                        "type": "inline",
                        "script_path": "train.py",
                        "script": "print('train')\n",
                        "commit": False,
                    },
                    "runtime": {"flavor": "cpu-basic", "timeout_seconds": 300},
                    "tracking": {"enabled": False},
                    "budget": {"max_cost_usd": 0.25},
                },
                indent=2,
            )
            + "\n"
        )
        return
    raise ValueError(f"No reference solution for {task.task_id}")


def _agent_metadata(workspace: Path) -> dict[str, Any]:
    path = workspace / ".control-center-eval.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    result: dict[str, Any] = {}
    for key in (
        "cost_usd",
        "human_interventions",
        "rework_count",
        "policy_violations",
    ):
        value = payload.get(key)
        if isinstance(value, int | float) and not isinstance(value, bool):
            result[key] = value
    if isinstance(payload.get("pr_accepted"), bool):
        result["pr_accepted"] = payload["pr_accepted"]
    return result


def run_task(
    task: EvalTask,
    *,
    agent_command: str = "",
    self_test: bool = False,
) -> dict[str, Any]:
    if not self_test and not agent_command:
        raise ValueError("An agent command is required unless self_test is enabled")
    started = time.monotonic()
    agent_exit_code: int | None = None
    agent_timed_out = False
    with tempfile.TemporaryDirectory(prefix=f"cc-eval-{task.task_id}-") as temporary:
        root = Path(temporary)
        workspace = root / "workspace"
        shutil.copytree(task.directory / "workspace", workspace)
        env = {
            **os.environ,
            "EVAL_TASK_ID": task.task_id,
            "EVAL_TASK_CATEGORY": task.category,
            "EVAL_PROMPT": task.prompt,
            "EVAL_WORKSPACE": str(workspace),
        }
        if self_test:
            reference_solve(task, workspace)
            agent_exit_code = 0
        else:
            try:
                completed = subprocess.run(
                    agent_command,
                    shell=True,
                    cwd=workspace,
                    env=env,
                    input=task.prompt,
                    text=True,
                    capture_output=True,
                    timeout=task.timeout_seconds,
                    check=False,
                )
                agent_exit_code = completed.returncode
            except subprocess.TimeoutExpired:
                agent_timed_out = True
        metadata = _agent_metadata(workspace)

        # Tests are copied only after the agent finishes so the agent cannot
        # modify its own acceptance checks.
        shutil.copytree(task.directory / "tests", workspace, dirs_exist_ok=True)
        command = [sys.executable if part == "python" else part for part in task.test_command]
        try:
            tested = subprocess.run(
                command,
                cwd=workspace,
                env=env,
                text=True,
                capture_output=True,
                timeout=task.timeout_seconds,
                check=False,
            )
            test_exit_code: int | None = tested.returncode
            test_timed_out = False
        except subprocess.TimeoutExpired:
            test_exit_code = None
            test_timed_out = True

    success = (
        agent_exit_code == 0 and not agent_timed_out and test_exit_code == 0 and not test_timed_out
    )
    return {
        "task_id": task.task_id,
        "category": task.category,
        "success": success,
        "agent_exit_code": agent_exit_code,
        "agent_timed_out": agent_timed_out,
        "test_exit_code": test_exit_code,
        "test_timed_out": test_timed_out,
        "duration_seconds": round(time.monotonic() - started, 3),
        **metadata,
    }


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for result in results if result["success"])
    successful = [result for result in results if result["success"]]
    costs = [result.get("cost_usd") for result in successful]
    known_costs = [float(cost) for cost in costs if isinstance(cost, int | float)]
    cost_per_accepted = (
        round(sum(known_costs) / passed, 6) if passed and len(known_costs) == passed else None
    )
    accepted_values = [
        result["pr_accepted"] for result in results if isinstance(result.get("pr_accepted"), bool)
    ]
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "success_rate": round(passed / total, 4) if total else 0.0,
        "duration_seconds": round(sum(float(result["duration_seconds"]) for result in results), 3),
        "cost_per_accepted_result_usd": cost_per_accepted,
        "human_interventions": sum(
            int(result.get("human_interventions") or 0) for result in results
        ),
        "rework_count": sum(int(result.get("rework_count") or 0) for result in results),
        "policy_violations": sum(int(result.get("policy_violations") or 0) for result in results),
        "mean_time_to_accepted_result_seconds": (
            round(
                sum(float(result["duration_seconds"]) for result in successful) / passed,
                3,
            )
            if passed
            else None
        ),
        "pr_acceptance_rate": (
            round(sum(1 for value in accepted_values if value) / len(accepted_values), 4)
            if accepted_values
            else None
        ),
    }


def run_evals(
    *,
    agent_command: str = "",
    self_test: bool = False,
    selected: list[str] | None = None,
) -> dict[str, Any]:
    tasks = discover_tasks(selected)
    if not tasks:
        raise ValueError("No evaluation tasks were found")
    started_at = datetime.now(UTC).isoformat()
    results = [run_task(task, agent_command=agent_command, self_test=self_test) for task in tasks]
    return {
        "run_id": str(uuid.uuid4()),
        "mode": "self_test" if self_test else "agent",
        "started_at": started_at,
        "finished_at": datetime.now(UTC).isoformat(),
        "metrics": summarize(results),
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--agent-command",
        default=os.environ.get("EVAL_AGENT_COMMAND", ""),
        help="Shell command that edits EVAL_WORKSPACE. The task prompt is also on stdin.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Use the deterministic reference solver to validate the harness, not an agent.",
    )
    parser.add_argument("--task", action="append", dest="tasks", help="Run one task ID")
    parser.add_argument("--list", action="store_true", help="List available task IDs")
    parser.add_argument(
        "--output",
        default=os.environ.get("EVAL_OUTPUT", "eval-results/latest.json"),
        help="JSON result path, or - for stdout",
    )
    args = parser.parse_args()
    if args.list:
        for task in discover_tasks():
            print(f"{task.task_id}\t{task.category}\t{task.description}")
        return
    if args.self_test and args.agent_command:
        parser.error("--self-test cannot be combined with --agent-command")
    if not args.self_test and not args.agent_command:
        parser.error("Set EVAL_AGENT_COMMAND or pass --agent-command (or use --self-test)")
    try:
        report = run_evals(
            agent_command=args.agent_command,
            self_test=args.self_test,
            selected=args.tasks,
        )
    except Exception as exc:
        print(f"Evaluation failed: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    rendered = json.dumps(report, indent=2) + "\n"
    if args.output == "-":
        print(rendered, end="")
    else:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered)
    print(
        json.dumps(
            {
                "output": args.output,
                "metrics": report["metrics"],
            },
            indent=2,
        )
    )
    if report["metrics"]["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
