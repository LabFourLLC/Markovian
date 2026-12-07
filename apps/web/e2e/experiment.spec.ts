import { createIssue, createProject, expect, test } from "./fixtures";

test("approved experiment specs can be submitted and tracked", async ({ page }) => {
  const project = await createProject(page, "Experiment flow");
  const issue = await createIssue(page, project.id, "Experiment UI issue");
  const artifactId = "77777777-7777-7777-7777-777777777777";
  const jobId = "88888888-8888-8888-8888-888888888888";
  const now = new Date().toISOString();
  let submitted = false;
  const spec = {
    name: "UI experiment",
    description: "",
    source: {
      type: "github",
      repository_id: null,
      ref: "main",
      script_path: "train.py",
      working_directory: "",
      command: ["python", "train.py"],
      script: null,
      commit: false,
      branch: null,
      base_branch: "main",
      open_pull_request: false,
    },
    runtime: {
      image: "python:3.12",
      flavor: "cpu-basic",
      timeout_seconds: 600,
      env: {},
      needs_hf_token: false,
    },
    tracking: {
      enabled: true,
      entity: "team",
      project: "experiments",
      run_name: "UI experiment",
      group: "",
      tags: [],
    },
    budget: { max_cost_usd: 0 },
  };
  const job = {
    id: jobId,
    workspace_id: project.workspace_id,
    project_id: project.id,
    issue_id: issue.id,
    run_id: null,
    artifact_id: artifactId,
    connection_id: "99999999-9999-9999-9999-999999999999",
    wandb_connection_id: null,
    provider: "huggingface",
    external_id: "hf-job-ui",
    namespace: "team",
    name: "UI experiment",
    status: "SCHEDULING",
    spec_hash: "hash",
    spec_snapshot: spec,
    hardware_flavor: "cpu-basic",
    timeout_seconds: 600,
    estimated_cost_usd: 0.01,
    actual_cost_usd: 0,
    logs_tail: "",
    metrics: {},
    result_summary: "",
    wandb_entity: "team",
    wandb_project: "experiments",
    wandb_run_id: "runid",
    wandb_run_url: "https://wandb.ai/team/experiments/runs/runid",
    script_repository: "example/repo",
    script_branch: "main",
    script_path: "train.py",
    script_commit_sha: "abc123",
    script_pr_url: "",
    error: null,
    submitted_at: now,
    started_at: null,
    completed_at: null,
    last_synced_at: now,
    created_at: now,
    updated_at: now,
  };

  await page.route("**/api/v1/integrations", (route) =>
    route.fulfill({
      json: [
        {
          id: "99999999-9999-9999-9999-999999999999",
          provider: "huggingface",
          name: "HF Jobs",
          status: "active",
          config: { namespace: "team" },
          created_at: now,
          updated_at: now,
        },
        {
          id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
          provider: "wandb",
          name: "W&B",
          status: "active",
          config: { entity: "team" },
          created_at: now,
          updated_at: now,
        },
      ],
    }),
  );
  await page.route(`**/api/v1/projects/${project.id}/resources`, (route) =>
    route.fulfill({ json: [] }),
  );
  await page.route(`**/api/v1/issues/${issue.id}/artifacts`, (route) =>
    route.fulfill({
      json: [
        {
          id: artifactId,
          run_id: null,
          issue_id: issue.id,
          kind: "experiment_spec",
          name: "Experiment: UI experiment",
          uri: "",
          content: JSON.stringify(spec),
          approval_status: "approved",
          approved_by: null,
          approved_at: now,
          artifact_metadata: { source_type: "github" },
          created_at: now,
        },
      ],
    }),
  );
  await page.route(`**/api/v1/external-jobs?issue_id=${issue.id}`, (route) =>
    route.fulfill({ json: submitted ? [job] : [] }),
  );
  await page.route("**/api/v1/external-jobs", (route) => {
    submitted = true;
    return route.fulfill({ status: 201, json: job });
  });

  await page.goto(`/projects/${project.id}/issues/${issue.id}`);
  await page.getByRole("tab", { name: "Experiments" }).click();
  await expect(page.getByRole("heading", { name: "Experiments" })).toBeVisible();
  await expect(page.getByText("Experiment: UI experiment")).toBeVisible();
  await page.getByRole("button", { name: "Submit job" }).click();
  await expect(
    page.locator(".job-card").getByText("UI experiment", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("SCHEDULING")).toBeVisible();
});
