import { createProject, expect, test } from "./fixtures";

test("project planner produces an approvable changeset", async ({ page }) => {
  const project = await createProject(page, "Planner flow");
  await page.goto(`/projects/${project.id}`);
  await page.getByRole("button", { name: "Plan with agent" }).click();
  await page.getByRole("button", { name: "Generate plan" }).click();

  const approve = page.getByRole("button", { name: "Approve & apply" });
  await expect(approve).toBeVisible({ timeout: 45_000 });
  await approve.click();
  await expect(page.getByText("Changes applied to the project.")).toBeVisible();

  const response = await page.request.get(`/api/v1/projects/${project.id}/board`);
  expect(response.ok()).toBeTruthy();
  const board = await response.json();
  expect(board.issues.length).toBeGreaterThan(0);
});
