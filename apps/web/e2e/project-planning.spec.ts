import {
  createPlanRun,
  createProject,
  expect,
  test,
  waitForRun,
} from "./fixtures";

test("project planner produces an approvable changeset", async ({ page }) => {
  const project = await createProject(page, "Planner flow");
  await page.goto(`/projects/${project.id}`);
  await page.getByRole("button", { name: "Plan with agent" }).click();
  await page.getByRole("button", { name: "Generate plan" }).click();

  const approve = page.getByRole("button", { name: "Approve & apply" });
  await expect(approve).toBeVisible({ timeout: 45_000 });
  await expect(page.getByText("Review project changes")).toBeVisible();
  await expect(page.getByText("Foundation and first workflow").first()).toBeVisible();
  await expect(page.getByText("Reviewable project plan").first()).toBeVisible();
  await expect(
    page.locator(".proposal-card").getByText(/The proposal is visible before changes/),
  ).toBeVisible();
  await expect(page.getByText("Raw planner output (JSON)")).toBeVisible();
  await approve.click();
  await expect(page.getByText(/Agent proposal applied/)).toBeVisible();

  const response = await page.request.get(`/api/v1/projects/${project.id}/board`);
  expect(response.ok()).toBeTruthy();
  const board = await response.json();
  expect(board.issues.length).toBeGreaterThan(0);
});

test("inbox opens the full proposal review directly", async ({ page }) => {
  const project = await createProject(page, "Inbox proposal flow");
  const run = await createPlanRun(page, project.id);
  await waitForRun(page, run.id);
  const proposalsResponse = await page.request.get(
    `/api/v1/proposals?project_id=${project.id}&status=pending`,
  );
  const proposals = await proposalsResponse.json();
  expect(proposals.length).toBeGreaterThan(0);
  const proposal = proposals[0];

  await page.goto("/inbox");
  const inboxLink = page.locator(`a[href*="proposal=${proposal.id}"]`);
  await expect(inboxLink).toBeVisible();
  await inboxLink.click();

  await expect(page).toHaveURL(
    new RegExp(`/projects/${project.id}\\?proposal=${proposal.id}`),
  );
  await expect(page.getByText("Review project changes")).toBeVisible();
  await expect(
    page.locator(".proposal-card").getByText("Implement proposal review and approval"),
  ).toBeVisible();
  await expect(page.getByText("3 pt")).toBeVisible();
});
