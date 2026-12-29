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


test("workbench resumes and deletes source-grounded practice sessions", async ({ page }) => {
  const sessionId = "a".repeat(32);
  const evidence = [{
    evidence_id: "P1",
    job_id: "b".repeat(32),
    source: "speech transcript",
    timestamp_seconds: 12,
    text: "Mitochondria generate ATP through cellular respiration.",
    matched_terms: ["mitochondria", "ATP"],
  }];
  const session = {
    session_id: sessionId,
    stage: "solution_revealed",
    question: "Explain ATP generation in mitochondria.",
    hint: "Start by identifying the organelle and energy carrier.",
    evidence,
    attempts: [{
      learner_step: "Mitochondria convert energy from nutrients into ATP.",
      feedback: "This is supported by the cited lecture excerpt.",
    }],
    solution: "The lecture describes ATP generation during cellular respiration.",
    cloud_processing: false,
  };
  await page.route("**/api/v1/library/practice", (route) => route.fulfill({
    json: { ...session, stage: "awaiting_step", attempts: [], solution: undefined },
  }));
  await page.route("**/api/v1/library/practice/step", (route) => route.fulfill({
    json: { session_id: sessionId, stage: "awaiting_step", step_count: 1, feedback: "This is supported by the cited lecture excerpt.", can_reveal_solution: true },
  }));
  await page.route("**/api/v1/library/practice/solution", (route) => route.fulfill({
    json: { ...session, stage: "solution_revealed" },
  }));
  await page.route("**/api/v1/library/practice/sessions?limit=10", (route) => route.fulfill({
    json: { count: 1, sessions: [{ session_id: sessionId, question: session.question, stage: "solution_revealed", attempt_count: 1, evidence_count: 1 }] },
  }));
  await page.route("**/api/v1/library/practice/sessions/" + sessionId, (route) => {
    if (route.request().method() === "DELETE") return route.fulfill({ json: { status: "deleted", session_id: sessionId } });
    return route.fulfill({ json: session });
  });

  await page.goto("/workbench");
  await page.getByLabel("صورت مسئله").fill(session.question);
  await page.getByRole("button", { name: "شروع تمرین با منابع درس‌های من" }).click();
  await expect(page.getByText(session.hint)).toBeVisible();
  await expect(page.getByText("Mitochondria generate ATP through cellular respiration.", { exact: true })).toBeVisible();
  await page.getByLabel("گام بعدی استدلالت را بنویس").fill("Mitochondria convert energy into ATP.");
  await page.getByRole("button", { name: "ثبت و دریافت بازخورد" }).click();
  await expect(page.getByText("This is supported by the cited lecture excerpt.")).toBeVisible();
  await page.getByRole("button", { name: "نمایش توضیح کامل" }).click();
  await expect(page.getByText(session.solution)).toBeVisible();

  await page.reload();
  await page.getByLabel("صورت مسئله").fill("A different practice question for the next session.");
  await page.getByRole("button", { name: "تمرین‌های ذخیره‌شده" }).click();
  await page.getByRole("button", { name: /Explain ATP generation in mitochondria/ }).click();
  await expect(page.getByText(session.solution)).toBeVisible();
  await page.getByRole("button", { name: "حذف این جلسه از حافظهٔ محلی" }).click();
  await expect(page.getByText(session.solution)).toHaveCount(0);
});

test("workbench synthesizes and downloads a local WAV chunk", async ({ page }) => {
  const wav = Buffer.concat([
    Buffer.from("RIFF"),
    Buffer.from([40, 0, 0, 0]),
    Buffer.from("WAVEfmt "),
    Buffer.from([16, 0, 0, 0, 1, 0, 1, 0, 64, 31, 0, 0, 128, 62, 0, 0, 2, 0, 16, 0]),
    Buffer.from("data"),
    Buffer.from([4, 0, 0, 0, 0, 0, 0, 0]),
  ]);
  await page.route("**/api/v1/workbench/audio-voices", (route) => route.fulfill({
    json: { voices: [{ id: "voice-1", name: "Offline Test Voice" }], voice_count: 1, cloud_processing: false },
  }));
  await page.route("**/api/v1/workbench/audio-script", (route) => route.fulfill({
    json: { title: "Revision", format: "tts_ready_text", chunks: [{ index: 1, heading: "Part 1", text: "Mitochondria generate ATP during cellular respiration.", estimated_seconds_at_150_wpm: 3 }], audio_file_created: false, cloud_processing: false },
  }));
  await page.route("**/api/v1/workbench/audio-wav", (route) => route.fulfill({
    status: 200,
    contentType: "audio/wav",
    body: wav,
  }));
  await page.goto("/workbench");
  await page.getByRole("button", { name: /یادگیری شنیداری/ }).click();
  await page.getByLabel("عنوان محتوا").fill("Revision");
  await page.getByLabel("متن منبع").fill("Mitochondria generate ATP during cellular respiration. Enzymes accelerate biochemical reactions.");
  await page.getByRole("button", { name: /اجرا و مشاهده نتیجه/ }).click();
  await expect(page.getByText("Mitochondria generate ATP during cellular respiration.", { exact: true })).toBeVisible();
  await expect(page.getByLabel("صدای نصب‌شده روی سیستم")).toBeEnabled();
  await page.getByRole("button", { name: "تولید فایل صوتی WAV" }).click();
  await expect(page.locator("audio")).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "دانلود فایل صوتی WAV" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("ai-student-audio-part-1.wav");
});

test("workbench loads actual learner analytics and a capacity-aware review plan", async ({ page }) => {
  await page.route("**/api/v1/learning-analytics?*", (route) => route.fulfill({
    json: {
      processed_lecture_count: 3,
      available_lecture_count: 4,
      summary: { flashcards: 12, review_events: 8, due_flashcards: 3, quiz_attempts: 5, incorrect_quiz_attempts: 2, exam_attempts: 4, incorrect_exam_attempts: 1 },
      concepts: [{ concept_id: "c1", label: "Mitochondria", review_events: 4, incorrect_quiz_attempts: 1, incorrect_exam_attempts: 0, signal: "repeated_quiz_errors" }],
      cloud_processing: false,
    },
  }));
  await page.route("**/api/v1/study-plan?*", (route) => route.fulfill({
    json: {
      scheduled: { due_flashcards: 3, quiz_retries: 2, ai_exam_retries: 1, new_flashcards: 4 },
      unscheduled: { due_flashcards: 0, quiz_retries: 0, ai_exam_retries: 0, new_flashcards: 0 },
      days: [{ date: "2026-12-30", day_number: 1, capacity_minutes: 30, estimated_minutes: 10, tasks: [{ title: "Review due flashcards", item_count: 5 }] }],
    },
  }));
  await page.goto("/workbench");
  await page.getByRole("button", { name: /تحلیل عملکرد/ }).click();
  await page.getByRole("button", { name: "بارگذاری سوابق واقعی یادگیری من" }).click();
  await expect(page.getByText("فعالیت ثبت‌شده در کتابخانهٔ محلی")).toBeVisible();
  await expect(page.getByText("Mitochondria")).toBeVisible();
  await expect(page.getByText("برنامهٔ مرور هفت‌روزه")).toBeVisible();
  await expect(page.getByText(/بازبینی امتحان/)).toBeVisible();
});

test("workbench exposes a direct local backup download", async ({ page }) => {
  await page.goto("/workbench");
  const backup = page.getByRole("link", { name: "دریافت نسخه پشتیبان از داده‌های محلی" });
  await expect(backup).toBeVisible();
  await expect(backup).toHaveAttribute("href", /\/api\/v1\/data\/backup$/);
});

test("workbench restores a verified local backup and surfaces conflicts", async ({ page }) => {
  let conflict = false;
  await page.route("**/api/v1/data/restore", async (route) => {
    if (conflict) {
      await route.fulfill({ status: 409, json: { detail: "Restore would overwrite existing data; move or remove conflicting files first." } });
      return;
    }
    await route.fulfill({ status: 200, json: { restored: true, file_count: 3, total_size_bytes: 3072, overwrite: false } });
  });
  await page.goto("/workbench");
  await expect(page.getByRole("heading", { name: "بازیابی نسخه پشتیبان محلی" })).toBeVisible();
  const fileInput = page.getByLabel("انتخاب فایل پشتیبان");
  await fileInput.setInputFiles({ name: "ai-student-backup.zip", mimeType: "application/zip", buffer: Buffer.from("test archive") });
  await page.getByRole("button", { name: "بررسی و بازیابی بدون بازنویسی" }).click();
  await expect(page.getByRole("status")).toContainText("3 فایل با موفقیت بازیابی شد");
  conflict = true;
  await fileInput.setInputFiles({ name: "conflicting-backup.zip", mimeType: "application/zip", buffer: Buffer.from("another archive") });
  await page.getByRole("button", { name: "بررسی و بازیابی بدون بازنویسی" }).click();
  await expect(page.locator('section[aria-labelledby="backup-restore-title"] [role="alert"]')).toContainText("Restore would overwrite existing data");
});
