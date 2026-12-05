import { expect, test as base, type Page } from "@playwright/test";

const baseURL = process.env.E2E_BASE_URL ?? "http://127.0.0.1:13000";
const sessionToken = process.env.E2E_SESSION_TOKEN ?? "";

export const test = base.extend({
  context: async ({ context }, use) => {
    if (sessionToken) {
      await context.addCookies([
        {
          name: "cc_session",
          value: sessionToken,
          url: baseURL,
          httpOnly: true,
          sameSite: "Lax",
        },
      ]);
    }
    await use(context);
  },
});

export { expect };

export function uniqueKey(prefix = "E2E") {
  const suffix = `${Date.now()}${Math.floor(Math.random() * 1000)}`.slice(-7);
  return `${prefix}${suffix}`.slice(0, 12).toUpperCase();
}

export async function createProject(page: Page, name = "Browser E2E") {
  const response = await page.request.post("/api/v1/projects", {
    data: {
      key: uniqueKey(),
      name: `${name} ${Date.now()}`,
      description: "Created by Playwright hardening coverage",
    },
  });
  expect(response.ok()).toBeTruthy();
  return response.json();
}

export async function createIssue(page: Page, projectId: string, title: string) {
  const response = await page.request.post(`/api/v1/projects/${projectId}/issues`, {
    data: { title, description: "Browser E2E issue", priority: "high" },
  });
  expect(response.ok()).toBeTruthy();
  return response.json();
}

export async function createPlanRun(page: Page, projectId: string, issueId?: string) {
  const response = await page.request.post("/api/v1/agent-runs", {
    data: {
      agent_slug: issueId ? "software-engineer" : "project-planner",
      project_id: projectId,
      ...(issueId ? { issue_id: issueId } : {}),
      mode: "plan",
      prompt: issueId
        ? "Inspect the linked repository and produce a read-only implementation plan."
        : "Create a thin, end-to-end delivery plan with milestones and issues.",
    },
  });
  expect(response.ok()).toBeTruthy();
  return response.json();
}

export async function waitForRun(page: Page, runId: string, timeoutMs = 45_000) {
  await expect
    .poll(
      async () => {
        const response = await page.request.get(`/api/v1/agent-runs/${runId}`);
        if (!response.ok()) return "missing";
        const run = await response.json();
        return run.status as string;
      },
      { timeout: timeoutMs, intervals: [500, 1000, 2000] },
    )
    .toMatch(/succeeded|failed|cancelled|timed_out/);
  const response = await page.request.get(`/api/v1/agent-runs/${runId}`);
  return response.json();
}
