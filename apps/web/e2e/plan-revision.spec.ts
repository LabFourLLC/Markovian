import {
  createIssue,
  createProject,
  expect,
  test,
} from "./fixtures";

test("plan feedback creates a revised draft version that can be approved", async ({ page }) => {
  const project = await createProject(page, "Plan revision");
  const issue = await createIssue(page, project.id, "Rework the implementation plan");
  await page.goto(`/projects/${project.id}/issues/${issue.id}`);

  await page.getByRole("button", { name: "Plan implementation" }).click();
  await expect(page.getByText("Review required")).toBeVisible({ timeout: 45_000 });

  const feedback =
    "Split the migration into its own step and add a rollback test before the UI work.";
  await page.getByRole("button", { name: "Request changes" }).click();
  await page.getByLabel("Feedback / additional context").fill(feedback);
  await page.getByRole("button", { name: "Rework plan" }).click();

  await expect(page.getByText("Revision of an earlier plan")).toBeVisible({
    timeout: 45_000,
  });
  await expect(page.locator(".plan-revision-note")).toContainText(feedback);
  await expect(page.locator(".plan-history button")).toHaveCount(2);

  await page.getByRole("button", { name: "Approve plan" }).click();
  await expect(page.getByText("Plan approved")).toBeVisible();
  await expect(page.getByRole("button", { name: "Request changes" })).toHaveCount(0);
});