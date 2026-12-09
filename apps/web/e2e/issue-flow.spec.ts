import {
  createIssue,
  createProject,
  expect,
  test,
  waitForRun,
} from "./fixtures";

test("issue planning, approval, execution, and usage evidence", async ({ page }) => {
  const project = await createProject(page, "Issue flow");
  const issue = await createIssue(page, project.id, "Browser execution issue");
  await page.goto(`/projects/${project.id}/issues/${issue.id}`);

  await page.getByRole("button", { name: "Plan implementation" }).click();
  await expect(page.getByText("Review required")).toBeVisible({ timeout: 45_000 });
  await page.getByRole("button", { name: "Approve plan" }).click();
  await expect(page.getByText("Plan approved")).toBeVisible();
  await page.getByRole("button", { name: "Execute plan" }).click();

  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `/api/v1/agent-runs?issue_id=${issue.id}&mode=execute`,
        );
        const runs = await response.json();
        return runs[0]?.id as string | undefined;
      },
      { timeout: 20_000 },
    )
    .toBeTruthy();

  const runsResponse = await page.request.get(
    `/api/v1/agent-runs?issue_id=${issue.id}&mode=execute`,
  );
  const runs = await runsResponse.json();
  const completed = await waitForRun(page, runs[0].id);
  expect(completed.status).toBe("succeeded");
  expect(completed.usage.total_tokens).toBeGreaterThan(0);

  await page.goto(`/runs/${completed.id}`);
  await expect(page.getByTestId("usage-summary")).toContainText("Tokens:");
  await expect(page.getByText("Final response", { exact: true })).toBeVisible();
});
