import { strict as assert } from "node:assert";
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import AxeBuilder from "@axe-core/playwright";

const dir = process.env.MQ_ANDROID_BROWSER_EVIDENCE;
assert.ok(dir, "Set MQ_ANDROID_BROWSER_EVIDENCE to a private output directory.");
const base = process.env.MQ_ANDROID_BROWSER_ORIGIN ?? "http://127.0.0.1:3882";
const api = base + "/api/v1/projects/fixture/qa-sessions/qa/android";
const tokens = JSON.parse(await readFile(process.env.MQ_ANDROID_CREDENTIALS_FILE));
await mkdir(dir, { recursive: true, mode: 0o700 });
const browser = await chromium.launch({ executablePath: process.env.MQ_CHROMIUM_PATH });
const context = await browser.newContext({ acceptDownloads: true });
try {
  assert.equal((await context.request.get(api)).status(), 401);
  const page = await context.newPage();
  await page.goto(base + "/settings");
  await page.getByRole("combobox", { name: "Theme" }).selectOption("dark");
  await page.getByLabel("Operator token").fill(tokens.tester);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Sign out" }).waitFor();
  await page.getByRole("link", { name: "Dashboard" }).click();
  const existing = process.env.MQ_ANDROID_EXISTING_RUN;
  let id = existing;
  if (existing) {
    const persisted = await context.request.get(api + `/runs/${existing}`);
    assert.equal(persisted.status(), 200);
    assert.equal((await persisted.json()).status, "failed");
    await page.getByRole("button", { name: /save-count.*Failed/ }).first().click();
  } else {
    await page.getByRole("combobox", { name: "Scenario" }).selectOption("save-count");
    const started = page.waitForResponse((response) => response.url() === api + "/runs" && response.request().method() === "POST");
    await page.getByRole("button", { name: "Start test" }).click();
    const response = await started;
    assert.equal(response.status(), 201);
    ({ id } = await response.json());
    await page.getByRole("button", { name: "Cancel test" }).waitFor();
    await page.screenshot({ path: dir + "/en-dark-desktop-running.png", fullPage: true });
  }
  await page.getByRole("heading", { name: /save-count.*Failed/ }).waitFor({ timeout: 240000 });
  await page.getByText("The displayed text differs from the scenario assertion.").waitFor();
  const diagnostic = page.locator(".android-steps li").filter({ hasText: "one-save-counts-once" });
  await diagnostic.locator("summary").click();
  await diagnostic.locator("img").evaluate(async (img) => { await img.decode(); });
  const downloaded = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download JSON report" }).click();
  await (await downloaded).saveAs(dir + "/web-report.json");
  const result = JSON.parse(await readFile(dir + "/web-report.json"));
  assert.equal(result.status, "failed");
  assert.equal(result.inference_requests, 0);
  assert.deepEqual(result.steps.filter((step) => step.failure).map((step) => step.failure), ["unexpected_text"]);
  const screenshot = result.steps.find((step) => step.failure === "unexpected_text").screenshot;
  const image = await context.request.get(api + `/runs/${id}/evidence/${screenshot.path}`);
  assert.equal(image.status(), 200);
  assert.equal(createHash("sha256").update(await image.body()).digest("hex"), screenshot.sha256);
  await writeFile(dir + "/defect.png", await image.body());
  for (const [extension, mediaType] of [["html", "text/html"], ["md", "text/markdown"]]) {
    const exportResponse = await context.request.get(api + `/runs/${id}/report.${extension}?locale=ar`);
    assert.equal(exportResponse.status(), 200);
    assert.ok(exportResponse.headers()["content-type"].startsWith(mediaType));
    assert.equal(exportResponse.headers()["content-language"], "ar");
    const content = await exportResponse.text();
    assert.ok(content.includes("تقرير اختبار أندرويد"));
    assert.ok(content.includes(screenshot.path));
    await writeFile(dir + `/web-report.ar.${extension}`, content);
  }
  const paginated = await context.request.get(api + "?offset=99");
  assert.equal(paginated.status(), 200);
  assert.deepEqual((await paginated.json()).runs, []);
  await page.getByRole("heading", { name: "Android tests" }).scrollIntoViewIfNeeded();
  const alternate = await browser.newContext();
  await alternate.request.post(base + "/api/session", { headers: { Origin: base, Authorization: `Bearer ${tokens.other}` } });
  assert.equal((await alternate.request.get(api + `/runs/${id}`)).status(), 403);
  assert.equal((await alternate.request.get(api + `/runs/${id}/evidence/step-09.png`)).status(), 403);
  assert.equal((await context.request.get(api.replace("/fixture/", "/another/"))).status(), 403);
  assert.equal((await context.request.post(api + "/runs", { headers: { Origin: "http://other.test" }, data: { scenario: "review" } })).status(), 403);
  await alternate.close();
  for (const language of ["en", "ar"]) for (const theme of ["dark", "light"]) {
    await page.evaluate(({ language, theme }) => {
      localStorage.setItem("nexvary-language", language);
      localStorage.setItem("nexvary-theme", theme);
    }, { language, theme });
    for (const [size, viewport] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844 }]]) {
      await page.setViewportSize(viewport);
      await page.reload();
      await page.getByRole("heading", { name: language === "en" ? "Android tests" : "اختبارات أندرويد" }).waitFor();
      await page.getByRole("button", { name: /save-count.*(?:Failed|فاشل)/ }).first().click();
      await page.locator(".android-steps li").filter({ hasText: "one-save-counts-once" }).locator("summary").click();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      assert.deepEqual(audit.violations.map(({ id, nodes }) => ({ id, targets: nodes.map(({ target }) => target) })), []);
      await page.screenshot({ path: dir + `/${language}-${theme}-${size}-results.png`, fullPage: true });
    }
  }
  if (!existing) {
    await page.evaluate(() => {
      localStorage.setItem("nexvary-language", "en");
      localStorage.setItem("nexvary-theme", "dark");
    });
    await page.reload();
    await page.getByRole("combobox", { name: "Scenario" }).selectOption("review");
    await page.getByRole("button", { name: "Start test" }).click();
    await page.getByRole("button", { name: "Cancel test" }).waitFor();
    await page.waitForTimeout(14000);
    await page.getByRole("button", { name: "Cancel test" }).click();
    await page.getByRole("heading", { name: /review.*Cancelled/ }).waitFor({ timeout: 45000 });
    const control = await context.request.get(api);
    const overview = await control.json();
    const cancelled = overview.runs.find((r) => r.scenario === "review" && r.status === "cancelled");
    assert.ok(cancelled);
    const cancellation = await (await context.request.get(api + `/runs/${cancelled.id}`)).json();
    assert.equal(cancellation.cleanup.status, "passed");
    await writeFile(dir + "/web-cancel.json", JSON.stringify(cancellation, null, 2) + "\n");
    console.log("Browser Android defect result, evidence, scoped denial, 8 accessibility/locale variants and cancellation passed.");
  } else {
    console.log("Persisted Android report, verified screenshot hash, localized exports, pagination and 8 visual/accessibility variants passed.");
  }
} finally {
  await browser.close();
}
