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


test("video upload can be cancelled and retried without selecting the file again", async ({ page }) => {
  let uploadCalls = 0;
  await page.route("**/api/v1/videos", async (route) => {
    uploadCalls += 1;
    if (uploadCalls === 1) {
      await new Promise((resolve) => setTimeout(resolve, 700));
      try {
        await route.fulfill({ json: { job_id: "c".repeat(32), status: "uploaded" } });
      } catch {
        // The first request is expected to be aborted by the learner.
      }
      return;
    }
    await route.fulfill({ json: { job_id: "d".repeat(32), status: "uploaded" } });
  });
  await page.route("**/api/v1/videos/" + "d".repeat(32), (route) => route.fulfill({
    json: { job_id: "d".repeat(32), status: "uploaded", audio_extracted: false, transcribed: false, ocr_completed: false, keyframe_count: 0, cloud_processing: false },
  }));
  await page.route("**/api/v1/videos/" + "d".repeat(32) + "/timeline", (route) => route.fulfill({ json: { timeline: [] } }));

  await page.goto("/");
  await page.locator('input[type="file"]').first().setInputFiles({
    name: "retry-lecture.mp4",
    mimeType: "video/mp4",
    buffer: Buffer.from("retry-test-video-content"),
  });

  await page.getByRole("button", { name: /Upload lecture/i }).click();
  await expect(page.getByRole("button", { name: "Cancel" })).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText(/Upload cancelled/i)).toBeVisible();
  await expect(page.getByRole("button", { name: /Retry upload/i })).toBeEnabled();

  await page.getByRole("button", { name: /Retry upload/i }).click();
  await expect(page.getByText(/Upload complete/i)).toBeVisible();
  expect(uploadCalls).toBe(2);
});


test("learning workbench exposes all five local learning tools", async ({ page }) => {
  await page.route("**/api/v1/workbench/problem-solver", (route) => route.fulfill({
    json: {
      problem: "Explain a reaction.",
      learner_level: "intermediate",
      workflow: [
        { step: 1, title: "Restate", prompt: "Rewrite the problem precisely." },
        { step: 2, title: "Extract", prompt: "List known facts." },
        { step: 3, title: "Plan", prompt: "State assumptions." },
        { step: 4, title: "Solve", prompt: "Choose a method." },
        { step: 5, title: "Verify", prompt: "Check the result." },
      ],
      clarifying_questions: ["What is expected?"],
      next_action: "Review the constraints.",
      generation_method: "deterministic_scaffold",
      limitation: "This endpoint structures reasoning; it does not solve the problem.",
    },
  }));
  await page.route("**/api/v1/workbench/presentation-outline", (route) => route.fulfill({
    json: {
      title: "Test deck",
      slide_count: 3,
      editable: true,
      source_traceable: true,
      limitation: "Test outline.",
      slides: [
        { slide: 1, kind: "title", title: "Test deck", key_points: [], source_excerpt: null },
        { slide: 2, kind: "objectives", title: "Objectives", key_points: ["Explain the source"], source_excerpt: null },
        { slide: 3, kind: "conclusion", title: "Conclusion", key_points: ["Recall the key idea"], source_excerpt: null },
      ],
    },
  }));
  await page.route("**/api/v1/workbench/presentation-pptx", (route) => route.fulfill({
    status: 200,
    contentType: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    body: Buffer.from("mock-pptx-file"),
  }));
  await page.goto("/workbench");
  await expect(page.getByRole("heading", { level: 1, name: "کارگاه یکپارچه یادگیری" })).toBeVisible();
  await expect(page.getByRole("button", { name: /مربی زبان/ })).toBeVisible();
  await page.getByLabel("صورت مسئله").fill("Explain why a reaction changes with temperature.");
  await page.getByRole("button", { name: /اجرا و مشاهده نتیجه/ }).click();
  await expect(page.getByText("1. Restate")).toBeVisible();
  await page.getByRole("button", { name: /مربی زبان/ }).click();
  await expect(page.getByRole("heading", { name: "تمرین بازیابی فعال بساز" })).toBeVisible();
  await page.getByRole("button", { name: /طرح ارائه/ }).click();
  await expect(page.getByRole("heading", { name: "طرح اسلایدهای قابل ویرایش بساز" })).toBeVisible();
  await page.getByLabel("متن منبع").fill("Cells contain membranes. Mitochondria generate ATP. Ribosomes synthesize proteins.");
  await page.getByRole("button", { name: /اجرا و مشاهده نتیجه/ }).click();
  await expect(page.getByText("SLIDE 1 · title")).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: /دریافت فایل پاورپوینت قابل ویرایش/ }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("ai-student-presentation.pptx");
  await page.getByRole("button", { name: /یادگیری شنیداری/ }).click();
  await expect(page.getByRole("heading", { name: "متن آموزشی شنیداری آماده کن" })).toBeVisible();
  await page.getByRole("button", { name: /تحلیل عملکرد/ }).click();
  await expect(page.getByRole("heading", { name: "فعالیت واقعی یادگیری را ثبت کن" })).toBeVisible();
});
