import { createIssue, createProject, expect, test } from "./fixtures";

test("project status, milestones, deliverables, and repositories are manageable", async ({
  page,
}) => {
  const project = await createProject(page, "Project management flow");
  const milestoneResponse = await page.request.post(
    `/api/v1/projects/${project.id}/milestones`,
    {
      data: {
        title: "M1 - First slice",
        description: "Initial milestone",
        due_date: null,
        position: 0,
      },
    },
  );
  expect(milestoneResponse.ok()).toBeTruthy();
  const milestone = await milestoneResponse.json();
  const deliverableResponse = await page.request.post(
    `/api/v1/projects/${project.id}/deliverables`,
    {
      data: {
        title: "Working baseline",
        description: "",
        acceptance_criteria: "Tests pass",
        milestone_id: milestone.id,
        position: 0,
      },
    },
  );
  expect(deliverableResponse.ok()).toBeTruthy();
  const deliverable = await deliverableResponse.json();

  await page.goto("/projects");
  const card = page.locator(".project-card").filter({ hasText: project.name });
  await card.locator(".project-status-select select").selectOption("paused");
  await expect
    .poll(async () => {
      const response = await page.request.get(`/api/v1/projects/${project.id}`);
      return (await response.json()).status as string;
    })
    .toBe("paused");

  await page.goto(`/projects/${project.id}`);
  await page.getByRole("tab", { name: /Milestones/ }).click();
  const milestoneCard = page
    .locator(".collection-card")
    .filter({ hasText: "M1 - First slice" });
  await milestoneCard.getByRole("button", { name: /Edit/ }).click();
  await page.locator(".modal input").first().fill("M1 - Edited slice");
  await page.locator(".modal select").first().selectOption("in_progress");
  await page.getByRole("button", { name: "Save milestone" }).click();
  await expect(
    page.locator(".collection-card").filter({ hasText: "M1 - Edited slice" }),
  ).toBeVisible();

  await page.getByRole("tab", { name: /Deliverables/ }).click();
  const deliverableCard = page
    .locator(".collection-card")
    .filter({ hasText: "Working baseline" });
  await deliverableCard.getByRole("button", { name: /Edit/ }).click();
  await page.locator(".modal select").nth(1).selectOption("completed");
  await page.getByRole("button", { name: "Save deliverable" }).click();
  await expect
    .poll(async () => {
      const response = await page.request.get(
        `/api/v1/projects/${project.id}/deliverables`,
      );
      const items = await response.json();
      return items.find((item: { id: string }) => item.id === deliverable.id)?.status;
    })
    .toBe("completed");

  await page.getByRole("tab", { name: /Repositories/ }).click();
  await expect(
    page.getByRole("heading", { name: "Repositories", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Linked to this project")).toBeVisible();
});

test("projects can be deleted from the projects page", async ({ page }) => {
  const project = await createProject(page, "Disposable project");
  await page.goto("/projects");
  const card = page.locator(".project-card").filter({ hasText: project.name });
  await card.getByRole("button", { name: `Delete ${project.name}` }).click();
  await expect(page.getByText(/This permanently removes its milestones/)).toBeVisible();
  await page.getByRole("button", { name: "Delete project", exact: true }).click();
  await expect(card).toHaveCount(0);
  const response = await page.request.get(`/api/v1/projects/${project.id}`);
  expect(response.status()).toBe(404);
});

test("board cards open on click and move between columns with a drag overlay", async ({
  page,
}) => {
  const project = await createProject(page, "Board interaction flow");
  const issue = await createIssue(page, project.id, "Clickable board issue");
  const boardResponse = await page.request.get(`/api/v1/projects/${project.id}/board`);
  const board = await boardResponse.json();
  const targetState = board.states[1];

  await page.goto(`/projects/${project.id}`);
  const card = page.locator(".issue-card").filter({ hasText: issue.title });
  const cardBox = await card.boundingBox();
  expect(cardBox).not.toBeNull();
  await page.mouse.click(
    cardBox!.x + cardBox!.width / 2,
    cardBox!.y + Math.min(35, cardBox!.height / 2),
  );
  await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/issues/${issue.id}`));

  await page.goto(`/projects/${project.id}`);
  const sourceCard = page.locator(".issue-card").filter({ hasText: issue.title });
  const targetColumn = page.locator(".board-column").nth(1);
  const sourceBox = await sourceCard.boundingBox();
  const targetBox = await targetColumn.boundingBox();
  expect(sourceBox).not.toBeNull();
  expect(targetBox).not.toBeNull();
  await page.mouse.move(
    sourceBox!.x + sourceBox!.width / 2,
    sourceBox!.y + Math.min(40, sourceBox!.height / 2),
  );
  await page.mouse.down();
  await page.mouse.move(
    sourceBox!.x + sourceBox!.width / 2 + 15,
    sourceBox!.y + Math.min(45, sourceBox!.height / 2),
    { steps: 5 },
  );
  await page.mouse.move(
    targetBox!.x + targetBox!.width / 2,
    targetBox!.y + 100,
    { steps: 15 },
  );
  await expect(page.locator(".drag-overlay-card")).toBeVisible();
  await expect(targetColumn).toHaveClass(/over/);
  await page.mouse.up();

  await expect
    .poll(async () => {
      const response = await page.request.get(`/api/v1/issues/${issue.id}`);
      return (await response.json()).state_id as string;
    })
    .toBe(targetState.id);
});