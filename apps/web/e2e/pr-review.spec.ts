import {
  createIssue,
  createPlanRun,
  createProject,
  expect,
  test,
} from "./fixtures";

test("PR feedback can be reviewed and approved for continuation", async ({ page }) => {
  const project = await createProject(page, "Review flow");
  const issue = await createIssue(page, project.id, "Review feedback issue");
  const run = await createPlanRun(page, project.id, issue.id);
  const pullRequestId = "11111111-1111-1111-1111-111111111111";
  const feedbackId = "22222222-2222-2222-2222-222222222222";
  const artifactId = "33333333-3333-3333-3333-333333333333";
  const now = new Date().toISOString();

  await page.route(`**/api/v1/issues/${issue.id}/pull-requests`, (route) =>
    route.fulfill({
      json: [
        {
          id: pullRequestId,
          workspace_id: project.workspace_id,
          project_id: project.id,
          issue_id: issue.id,
          run_id: run.id,
          connection_id: "44444444-4444-4444-4444-444444444444",
          repository_id: "55555555-5555-5555-5555-555555555555",
          provider: "github",
          number: 42,
          url: "https://github.com/example/repo/pull/42",
          title: "Browser PR",
          state: "open",
          is_draft: true,
          merged: false,
          head_branch: "agent/42-test",
          base_branch: "main",
          head_sha: "abc123",
          review_status: "changes_requested",
          checks_status: "failing",
          checks_summary: { total: 1, passing: 0, failing: 1, pending: 0 },
          provider_created_at: now,
          provider_updated_at: now,
          last_synced_at: now,
          created_at: now,
          updated_at: now,
        },
      ],
    }),
  );
  await page.route(`**/api/v1/pull-requests/${pullRequestId}/checks`, (route) =>
    route.fulfill({
      json: [
        {
          id: "66666666-6666-6666-6666-666666666666",
          pull_request_id: pullRequestId,
          external_id: "1",
          name: "unittest",
          status: "completed",
          conclusion: "failure",
          url: "https://github.com/example/repo/runs/1",
          started_at: now,
          completed_at: now,
          updated_at: now,
        },
      ],
    }),
  );
  await page.route(`**/api/v1/pull-requests/${pullRequestId}/feedback`, (route) =>
    route.fulfill({
      json: [
        {
          id: feedbackId,
          workspace_id: project.workspace_id,
          pull_request_id: pullRequestId,
          kind: "review",
          external_id: "10",
          author: "reviewer",
          body: "Please add the missing regression test.",
          url: "https://github.com/example/repo/pull/42#review-10",
          path: null,
          line: null,
          state: "changes_requested",
          provider_created_at: now,
          provider_updated_at: now,
          created_at: now,
        },
      ],
    }),
  );
  await page.route(`**/api/v1/pull-requests/${pullRequestId}/continuations`, (route) =>
    route.fulfill({
      status: 201,
      json: {
        run: {
          ...run,
          mode: "revise",
          status: "awaiting_approval",
          pull_request_id: pullRequestId,
          approval_artifact_id: artifactId,
        },
        approval_artifact: {
          id: artifactId,
          run_id: run.id,
          issue_id: issue.id,
          kind: "continuation_plan",
          name: "PR #42 feedback continuation",
          uri: "",
          content: "# Continuation\n\nAdd the missing regression test.",
          approval_status: "draft",
          approved_by: null,
          approved_at: null,
          artifact_metadata: {},
          created_at: now,
        },
      },
    }),
  );
  await page.route(`**/api/v1/artifacts/${artifactId}/decision`, (route) =>
    route.fulfill({
      json: {
        id: artifactId,
        run_id: run.id,
        issue_id: issue.id,
        kind: "continuation_plan",
        name: "PR #42 feedback continuation",
        uri: "",
        content: "# Continuation\n\nAdd the missing regression test.",
        approval_status: "approved",
        approved_by: null,
        approved_at: now,
        artifact_metadata: {},
        created_at: now,
      },
    }),
  );

  await page.goto(`/projects/${project.id}/issues/${issue.id}`);
  await expect(page.getByText("Pull request #42")).toBeVisible();
  await expect(page.getByText("Review: changes requested")).toBeVisible();
  await page.locator(".feedback-item input").check();
  await page.getByRole("button", { name: "Prepare continuation" }).click();
  await expect(page.getByText("Review continuation scope")).toBeVisible();
  await page.getByRole("button", { name: "Approve & start" }).click();
  await expect(page.getByText("Review continuation scope")).toBeHidden();
});
