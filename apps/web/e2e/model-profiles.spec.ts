import { expect, test } from "./fixtures";

function uniqueSuffix() {
  return `${Date.now()}${Math.floor(Math.random() * 1000)}`.slice(-7);
}

test("same-provider profiles support per-agent model overrides", async ({ page }) => {
  const suffix = uniqueSuffix();
  const createdProfileIds: string[] = [];
  const base = {
    provider: "huggingface",
    base_url: "https://router.huggingface.co/v1",
    api_mode: "chat_completions",
    api_key: "hf_e2e_token",
    is_default: false,
  };
  const plannerProfile = {
    ...base,
    name: `e2e-hf-a-${suffix}`,
    model: "Qwen/Qwen2.5-Coder-32B-Instruct",
  };
  const executionProfile = {
    ...base,
    name: `e2e-hf-b-${suffix}`,
    model: "Qwen/Qwen2.5-Coder-7B-Instruct",
  };

  try {
    const first = await page.request.post("/api/v1/model-profiles", {
      data: plannerProfile,
    });
    expect(first.status()).toBe(201);
    createdProfileIds.push((await first.json()).id);

    const second = await page.request.post("/api/v1/model-profiles", {
      data: executionProfile,
    });
    expect(second.status()).toBe(201);
    createdProfileIds.push((await second.json()).id);

    const assigned = await page.request.put(
      "/api/v1/agents/project-planner/model-profile",
      {
        data: {
          profile_name: plannerProfile.name,
          model_override: executionProfile.model,
        },
      },
    );
    expect(assigned.ok()).toBeTruthy();
    expect(await assigned.json()).toEqual({
      profile_name: plannerProfile.name,
      model_override: executionProfile.model,
    });

    await page.goto("/settings/models");
    const plannerRow = page
      .locator(".agent-model-row")
      .filter({ hasText: "Project Planner" });
    await expect(plannerRow.locator("select")).toHaveValue(plannerProfile.name);
    await expect(plannerRow.locator("input")).toHaveValue(executionProfile.model);

    const revisedModel = "Qwen/Qwen2.5-Coder-14B-Instruct";
    await plannerRow.locator("input").fill(revisedModel);
    await plannerRow.locator("input").press("Tab");

    await expect
      .poll(async () => {
        const response = await page.request.get("/api/v1/agents/project-planner");
        if (!response.ok()) return null;
        return (await response.json()).model_override as string | null;
      })
      .toBe(revisedModel);

    await page.reload();
    await expect(plannerRow.locator("input")).toHaveValue(revisedModel);
  } finally {
    for (const id of createdProfileIds) {
      await page.request.delete(`/api/v1/model-profiles/${id}`);
    }
  }
});
