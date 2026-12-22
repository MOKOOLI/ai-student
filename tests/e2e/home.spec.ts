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
