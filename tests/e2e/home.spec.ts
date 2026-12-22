import { expect, test } from "@playwright/test";

test("homepage exposes the lecture and research workspaces", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("link", { name: "AI Student home" })).toBeVisible();
  await expect(
    page.getByRole("heading", { level: 1, name: /Turn every lecture into lasting knowledge/i }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { level: 2, name: "Start with a learning source" }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "Import a lecture" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "Research Library" })).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Search all research and Office documents" }),
  ).toBeVisible();
});

test("lecture upload stays gated until a video is selected", async ({ page }) => {
  await page.goto("/");

  const uploadButton = page.getByRole("button", { name: /Upload lecture/i });
  await expect(uploadButton).toBeDisabled();

  await page.locator('input[type="file"]').first().setInputFiles({
    name: "lecture.mp4",
    mimeType: "video/mp4",
    buffer: Buffer.from("smoke-test-placeholder"),
  });

  await expect(uploadButton).toBeEnabled();
});

test("guided practice keeps the worked solution gated until an intermediate attempt", async ({ page }) => {
  const evidence = [{
    evidence_id: "P1",
    job_id: "b".repeat(32),
    source: "speech transcript",
    timestamp_seconds: 12,
    text: "CAR T cells are engineered to recognize a target antigen.",
    matched_terms: ["car", "target"],
  }];

  await page.route("**/api/v1/library/practice", (route) => route.fulfill({
    json: {
      session_id: "a".repeat(32),
      stage: "awaiting_step",
      question: "Explain CAR T target recognition.",
      hint: "Start by identifying the target antigen.",
      evidence,
      processed_lecture_count: 2,
      skipped_lecture_count: 0,
      model: "test-model",
      cloud_processing: false,
    },
  }));
  await page.route("**/api/v1/library/practice/step", (route) => route.fulfill({
    json: {
      session_id: "a".repeat(32),
      stage: "awaiting_step",
      step_count: 1,
      feedback: "Your step identifies the target; next connect recognition to activation.",
      evidence,
      can_reveal_solution: true,
      cloud_processing: false,
    },
  }));
  await page.route("**/api/v1/library/practice/solution", (route) => route.fulfill({
    json: {
      session_id: "a".repeat(32),
      stage: "solution_revealed",
      solution: "The source-supported sequence is target recognition followed by T-cell activation.",
      evidence,
      model: "test-model",
      cloud_processing: false,
      limitation: "Test fixture.",
    },
  }));

  await page.goto("/");
  await page.getByRole("textbox", { name: "Practice problem" }).fill("Explain CAR T target recognition.");
  await page.getByRole("button", { name: "Start guided practice" }).click();

  await expect(page.getByText("Start by identifying the target antigen.")).toBeVisible();
  const revealButton = page.getByRole("button", { name: "Reveal worked explanation" });
  await expect(revealButton).toBeDisabled();

  await page.getByLabel("Write your next intermediate step").fill(
    "The engineered cell recognizes its target antigen.",
  );
  await page.getByRole("button", { name: "Submit intermediate step" }).click();
  await expect(
    page.getByText("Your step identifies the target; next connect recognition to activation."),
  ).toBeVisible();
  await expect(revealButton).toBeEnabled();

  await revealButton.click();
  await expect(
    page.getByText("The source-supported sequence is target recognition followed by T-cell activation."),
  ).toBeVisible();
});

test("primary navigation is reachable by keyboard", async ({ page }) => {
  await page.goto("/");

  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "AI Student home" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Workspace" })).toBeFocused();
});

test("workspace has no horizontal overflow at common mobile and tablet widths", async ({ page }) => {
  for (const width of [390, 430, 768]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1, name: /Turn every lecture into lasting knowledge/i })).toBeVisible();

    const diagnostics = await page.evaluate(() => {
      const offenders = Array.from(document.querySelectorAll("body *"))
        .map((element) => {
          const rect = element.getBoundingClientRect();
          const style = window.getComputedStyle(element);
          return {
            tag: element.tagName,
            className: typeof element.className === "string" ? element.className : "",
            left: Math.round(rect.left),
            right: Math.round(rect.right),
            width: Math.round(rect.width),
            scrollWidth: element.scrollWidth,
            clientWidth: element.clientWidth,
            overflowX: style.overflowX,
          };
        })
        .filter((item) => item.right > window.innerWidth + 1 || item.left < -1)
        .sort((a, b) => b.right - a.right)
        .slice(0, 12);
      return {
        viewport: document.documentElement.clientWidth,
        content: document.documentElement.scrollWidth,
        offenders,
      };
    });
    expect(
      diagnostics.content,
      `horizontal overflow at ${width}px: ${JSON.stringify(diagnostics.offenders)}`,
    ).toBeLessThanOrEqual(diagnostics.viewport);
  }
});
