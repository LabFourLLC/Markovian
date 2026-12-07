import { createIssue, createProject, expect, test } from "./fixtures";

test("approved experiment suites compare cases and promote a result", async ({ page }) => {
  const project = await createProject(page, "Experiment suite flow");
  const issue = await createIssue(page, project.id, "Experiment suite UI issue");
  const suiteId = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";
  const jobId = "cccccccc-cccc-cccc-cccc-cccccccccccc";
  const deliverableId = "dddddddd-dddd-dddd-dddd-dddddddddddd";
  const hfId = "99999999-9999-9999-9999-999999999999";
  const wandbId = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
  const now = new Date().toISOString();
  let promoted = false;

  await page.route("**/api/v1/integrations", (route) =>
    route.fulfill({
      json: [
        {
          id: hfId,
          provider: "huggingface",
          name: "HF Jobs",
          status: "active",
          config: { namespace: "team" },
          created_at: now,
          updated_at: now,
        },
        {
          id: wandbId,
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
    route.fulfill({ json: [] }),
  );
  await page.route(`**/api/v1/external-jobs?issue_id=${issue.id}`, (route) =>
    route.fulfill({ json: [] }),
  );
  await page.route(`**/api/v1/projects/${project.id}/deliverables`, (route) =>
    route.fulfill({
      json: [
        {
          id: deliverableId,
          project_id: project.id,
          milestone_id: null,
          title: "Best model",
          description: "",
          acceptance_criteria: "",
          status: "planned",
          position: 0,
        },
      ],
    }),
  );
  await page.route(`**/api/v1/experiment-suites?issue_id=${issue.id}`, (route) =>
    route.fulfill({
      json: [
        {
          id: suiteId,
          run_id: null,
          issue_id: issue.id,
          deliverable_id: null,
          external_job_id: null,
          kind: "experiment_suite",
          name: "Experiment suite: Learning rate sweep",
          uri: "",
          content: "{}",
          approval_status: "approved",
          approved_by: null,
          approved_at: now,
          artifact_metadata: {
            case_count: 1,
            comparison_metric: "accuracy",
          },
          created_at: now,
        },
      ],
    }),
  );
  await page.route(`**/api/v1/experiment-suites/${suiteId}/comparison`, (route) =>
    route.fulfill({
      json: {
        suite: {
          id: suiteId,
          name: "Learning rate sweep",
          approval_status: "approved",
          spec_hash: "suite-hash",
          case_count: 1,
          max_total_cost_usd: 1,
          max_jobs: 10,
          approval: null,
        },
        metric_key: "accuracy",
        direction: "maximize",
        jobs: [
          {
            job_id: jobId,
            case_key: "baseline",
            name: "Learning rate sweep / Baseline",
            status: "COMPLETED",
            parameters: { learning_rate: 0.1 },
            metric_key: "accuracy",
            metric_value: 0.93,
            hardware_flavor: "cpu-basic",
            duration_seconds: 120,
            estimated_cost_usd: 0.01,
            actual_cost_usd: null,
            cost_source: "hardware_estimate",
            external_id: "hf-job-suite",
            provider_url: "https://huggingface.co/jobs/team/hf-job-suite",
            wandb_run_url: "https://wandb.ai/team/experiments/runs/runid",
            script_repository: "",
            script_commit_sha: "",
            error: null,
            result_summary: "",
            promotions: promoted
              ? [
                  {
                    artifact_id: "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
                    deliverable_id: deliverableId,
                    name: "Promoted result",
                  },
                ]
              : [],
          },
        ],
        best_job_id: jobId,
        totals: {
          jobs: 1,
          completed: 1,
          failed: 0,
          running: 0,
          estimated_cost_usd: 0.01,
          actual_cost_usd: null,
        },
      },
    }),
  );
  await page.route(`**/api/v1/experiment-suites/${suiteId}/promote`, (route) => {
    promoted = true;
    return route.fulfill({
      status: 201,
      json: {
        id: "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
        run_id: null,
        issue_id: issue.id,
        deliverable_id: deliverableId,
        external_job_id: jobId,
        kind: "promoted_experiment_result",
        name: "Promoted result",
        uri: "https://wandb.ai/team/experiments/runs/runid",
        content: "",
        approval_status: "approved",
        approved_by: null,
        approved_at: now,
        artifact_metadata: {},
        created_at: now,
      },
    });
  });

  await page.goto(`/projects/${project.id}/issues/${issue.id}`);
  await page.getByRole("tab", { name: "Experiments" }).click();
  await expect(
    page.getByRole("heading", { name: "Experiment suites", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Experiment suite: Learning rate sweep")).toBeVisible();
  await expect(page.getByText("0.9300")).toBeVisible();
  await expect(page.getByText("Best accuracy")).toBeVisible();
  await page.getByRole("button", { name: "Promote" }).click();
  await expect(page.getByText("Promoted", { exact: true })).toBeVisible();
});