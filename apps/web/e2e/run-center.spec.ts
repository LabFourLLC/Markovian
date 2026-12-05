import {
  createPlanRun,
  createProject,
  expect,
  test,
  waitForRun,
} from "./fixtures";

test("Run Center and Inbox expose durable operational evidence", async ({ page }) => {
  const project = await createProject(page, "Operations flow");
  const run = await createPlanRun(page, project.id);
  const completed = await waitForRun(page, run.id);
  expect(completed.status).toBe("succeeded");

  await page.goto("/runs");
  await expect(page.getByRole("heading", { name: "Agent runs" })).toBeVisible();
  await expect(page.getByText(completed.prompt).first()).toBeVisible();
  await page.getByRole("link", { name: "Inspect" }).first().click();
  await expect(page).toHaveURL(new RegExp(`/runs/${completed.id}`));
  await expect(page.getByTestId("usage-summary")).toBeVisible();

  await page.goto("/inbox");
  await expect(page.getByRole("heading", { name: "Needs your attention" })).toBeVisible();
  await expect(page.getByText("Project plan ready for review").first()).toBeVisible();
});
