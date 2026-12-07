# Agent evaluations

This directory contains a small, provider-independent evaluation harness. It is scaffolding for nightly agent evaluations, not a claim that the included toy tasks measure production readiness.

## What it measures

Each task runs in a fresh temporary workspace. The harness:

1. Copies only the task's starting workspace.
2. Gives the agent the prompt through stdin and `EVAL_PROMPT`.
3. Lets the agent edit `EVAL_WORKSPACE`.
4. Copies hidden acceptance tests into the workspace **after** the agent exits.
5. Runs the task's test command and records a JSON report.

Reports include task success, duration, agent/test exit codes, optional cost and human-intervention metadata, PR acceptance/rework fields, and policy violations. Agent stdout/stderr is not persisted by default, reducing the chance of copying secrets into evaluation artifacts.

## Validate the harness

```bash
make eval-smoke
```

This uses a deterministic reference solver. It verifies task fixtures, hidden-test handling, and reporting. It does **not** evaluate an AI agent.

List tasks:

```bash
cd apps/api
uv run python -m control_center.scripts.eval_runner --list
```

## Run an agent

Set `EVAL_AGENT_COMMAND` to a trusted local wrapper that invokes your agent non-interactively:

```bash
cd /path/to/AIProjectApp
export EVAL_AGENT_COMMAND='your-agent-wrapper --non-interactive'
export EVAL_OUTPUT="eval-results/$(date +%Y%m%dT%H%M%S).json"
make eval
```

The command runs through the shell in the task workspace. Only use trusted commands; the harness does not sandbox the agent. The control-center executor remains the appropriate sandbox for real repository tasks.

Environment available to the agent:

| Variable | Meaning |
|---|---|
| `EVAL_TASK_ID` | Stable task identifier |
| `EVAL_TASK_CATEGORY` | `bugfix`, `feature`, or `experiment` |
| `EVAL_PROMPT` | Full task prompt; also supplied on stdin |
| `EVAL_WORKSPACE` | Temporary writable workspace |

An agent wrapper may write `.control-center-eval.json` with numeric `cost_usd`, `human_interventions`, `rework_count`, or `policy_violations`, and boolean `pr_accepted`. Unknown fields are ignored. Cost per accepted result is calculated only when every successful task reports cost, avoiding false precision.

## Nightly scheduling

Run the same command from cron or CI on a trusted runner with credentials injected by that system. Keep dated reports and alert on:

- falling success rate;
- any policy violation;
- increased human interventions or rework;
- increased time or cost per accepted result.

Example cron entry:

```cron
0 3 * * * cd /path/to/AIProjectApp && EVAL_AGENT_COMMAND='/trusted/agent-wrapper' EVAL_OUTPUT="/var/lib/control-center-evals/$(date +\%Y\%m\%dT\%H\%M\%S).json" make eval >> /var/log/control-center-evals.log 2>&1
```

## Extending the suite

Add `evals/tasks/<id>/` containing:

- `task.json` with ID, category, prompt, test command, and timeout;
- `workspace/` with the starting files visible to the agent;
- `tests/` with hidden acceptance tests copied in after the agent finishes.

Use realistic, disposable repositories for production evaluations. Keep provider-backed HF/W&B evaluations separate and explicitly gated, as with `docs/LIVE_SUITE_VALIDATION.md`.