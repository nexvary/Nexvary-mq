import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { en } from "../src/en";
import { ar } from "../src/ar";

test("locale catalogs have the same nonempty keys", () => {
  expect(Object.keys(ar).sort()).toEqual(Object.keys(en).sort());
  expect(Object.values(ar).every((value) => value.trim())).toBe(true);
  expect(Object.values(en).every((value) => value.trim())).toBe(true);
});

const variants = ([
  { language: "en", labels: en }, { language: "ar", labels: ar },
] as const).flatMap((locale) => (["light", "dark"] as const).flatMap((theme) => [
  { ...locale, theme, viewport: { width: 1440, height: 900 }, device: "desktop" },
  { ...locale, theme, viewport: { width: 390, height: 844 }, device: "mobile" },
] as const));

for (const { language, theme, viewport, device, labels } of variants) {
  test(`${language} ${theme} ${device}: four pages, saved preferences and accessibility`, async ({ page }, testInfo) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error" && /Content Security Policy/.test(message.text())) errors.push(message.text());
    });
    await page.setViewportSize(viewport);
    await page.goto("/settings");
    await expect(page.getByRole("heading", { name: en.settings, exact: true })).toBeVisible();
    await page.getByRole("combobox", { name: en.theme, exact: true }).selectOption(theme);
    await page.getByRole("combobox", { name: en.language, exact: true }).selectOption(language);
    const html = page.locator("html");
    await expect(html).toHaveAttribute("dir", language === "ar" ? "rtl" : "ltr");
    await expect(html).toHaveAttribute("lang", language);
    await expect(html).toHaveAttribute("data-theme", theme);
    await page.reload();
    await expect(page.getByRole("combobox", { name: labels.language, exact: true })).toHaveValue(language);
    await expect(page.getByRole("combobox", { name: labels.theme, exact: true })).toHaveValue(theme);
    await expect(page.getByLabel(labels.token, { exact: true })).toBeVisible();

    const navigation = page.getByRole("navigation", { name: labels.navigation });
    const views = [
      { nav: labels.settings, heading: labels.settings, file: "settings" },
      { nav: labels.dashboard, heading: labels.overview, file: "dashboard" },
      { nav: labels.system, heading: labels.system, file: "system" },
      { nav: labels.developer, heading: labels.developer, file: "developer" },
    ];
    for (const view of views) {
      await navigation.getByRole("link", { name: view.nav, exact: true }).click();
      await expect(page.getByRole("heading", { name: view.heading, exact: true, level: 1 })).toBeVisible();
      await expect(page.getByRole("banner").getByText(labels.connected, { exact: true })).toBeVisible();
      await expect(html).toHaveCSS("color-scheme", theme);
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(violations.map(({ id, nodes }) => ({ id, targets: nodes.map(({ target }) => target) }))).toEqual([]);
      if (view.file === "dashboard" ||
          (view.file === "system" && language === "ar" && device === "desktop" && theme === "light") ||
          (view.file === "developer" && language === "en" && device === "desktop" && theme === "dark") ||
          (view.file === "settings" && language === "ar" && device === "mobile" && theme === "dark")) {
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: testInfo.outputPath(`${language}-${theme}-${device}-${view.file}.png`), fullPage: true });
      }
    }
    await expect(page.getByRole("link", { name: new RegExp(labels.website) })).toHaveAttribute("href", "https://nexvary.com");
    await expect(page.getByRole("link", { name: new RegExp(labels.github) })).toHaveAttribute("href", "https://github.com/nexvary");
    await expect(page.getByRole("link", { name: new RegExp(labels.developerEmail) })).toHaveAttribute("href", "mailto:dev@nexvary.com");
    expect(errors).toEqual([]);
  });
}

test("system theme tracks the browser color scheme", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/settings");
  await expect(page.getByRole("combobox", { name: en.theme })).toHaveValue("system");
  await expect(page.locator("html")).toHaveCSS("color-scheme", "dark");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).toHaveCSS("color-scheme", "light");
});

test("same-origin session protects real runtime and supports logout", async ({ page }) => {
  await page.goto("/about/system");
  await expect(page.getByText(en.protected)).toBeVisible();
  const metadata = await (await page.request.get("/api/runtime")).json();
  await expect(page.getByText(metadata.version, { exact: true })).toBeVisible();
  expect((await page.request.get("/api/operator/runtime")).status()).toBe(401);

  await page.goto("/settings");
  await page.getByLabel(en.token).fill("wrong");
  await page.getByRole("button", { name: en.signIn, exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText(en.invalid);
  await page.getByLabel(en.token).fill(process.env.MQ_E2E_TOKEN!);
  await page.getByRole("button", { name: en.signIn, exact: true }).click();
  await expect(page.getByText(en.signedIn)).toBeVisible();
  const session = (await page.context().cookies()).find((cookie) => cookie.name === "nexvary-local-session");
  expect(session).toMatchObject({ httpOnly: true, sameSite: "Strict" });
  expect(await page.evaluate(() => document.cookie)).not.toContain("nexvary-local-session");
  await page.goto("/about/system");
  await expect(page.getByText(en.memory)).toBeVisible();
  await page.goto("/settings");
  await page.getByRole("button", { name: en.signOut }).click();
  await expect(page.getByLabel(en.token)).toBeVisible();
  expect((await page.request.get("/api/operator/runtime")).status()).toBe(401);
});

test("dashboard shows loading, a real network failure and recovery", async ({ page }) => {
  let resume: () => void;
  const gate = new Promise<void>((resolve) => { resume = resolve; });
  await page.route("**/api/runtime", async (route) => {
    await gate;
    await route.abort("failed");
  });
  await page.goto("/");
  await expect(page.getByRole("banner").getByText(en.loading)).toBeVisible();
  resume!();
  await expect(page.getByRole("alert")).toHaveText(en.connectionError);
  await page.unroute("**/api/runtime");
  await page.getByRole("button", { name: en.retry }).click();
  await expect(page.getByRole("banner").getByText(en.connected)).toBeVisible();
});

for (const { language, labels, theme, viewport, device } of variants) {
  test(`${language} ${theme} ${device}: scoped APK intake stages raw file bytes and shows the receipt`, async ({ page }, testInfo) => {
    await page.setViewportSize(viewport);
    await page.route("**/api/session", (route) => route.fulfill({ json: { role: "android" } }));
    await page.route("**/api/v1/android/scopes", (route) => route.fulfill({
      json: { project_id: "fixture", session_id: "qa", max_apk_bytes: 16 },
    }));
    await page.route("**/qa-sessions/qa/android", (route) => route.fulfill({
      json: { application: { package: "inc.nexvary.mq.smoke", version_code: 2 },
        device: null, worker: "ready", scenarios: ["review"], runs: [] },
    }));
    const digest = "a".repeat(64);
    const apk = Buffer.from([0x50, 0x4b, 3, 4, 5]);
    let sent = 0;
    await page.route("**/fixture/qa-sessions/qa/android/apk-candidates", async (route) => {
      expect(route.request().method()).toBe("POST");
      expect(route.request().headers()["content-type"]).toBe("application/vnd.android.package-archive");
      expect(route.request().postDataBuffer()).toEqual(apk);
      sent++;
      await route.fulfill({ status: 201, json: { status: "staged", sha256: digest, size_bytes: apk.length } });
    });
    await page.goto("/settings");
    await page.getByRole("combobox", { name: en.language, exact: true }).selectOption(language);
    await page.getByRole("combobox", { name: labels.theme, exact: true }).selectOption(theme);
    await page.getByRole("link", { name: labels.dashboard, exact: true }).click();
    const file = page.getByLabel(labels.androidApkFile, { exact: true });
    const button = page.getByRole("button", { name: labels.androidUpload, exact: true });
    await file.setInputFiles({ name: "large.apk", mimeType: "application/octet-stream", buffer: Buffer.alloc(17) });
    await expect(button).toBeDisabled();
    await expect(page.getByRole("alert")).toHaveText(labels.androidUploadSize);
    expect(sent).toBe(0);
    await file.setInputFiles({ name: "fixture.apk", mimeType: "application/octet-stream", buffer: apk });
    await button.click();
    await expect(page.getByRole("status")).toContainText(digest);
    expect(sent).toBe(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(violations.map(({ id }) => id)).toEqual([]);
    await page.screenshot({ path: testInfo.outputPath(`${language}-${theme}-${device}-apk-staged.png`), fullPage: true });
  });
}

test("the idle Android dashboard updates device readiness and disables starting on disconnect", async ({ page }) => {
  await page.clock.install();
  await page.route("**/api/session", (route) => route.fulfill({ json: { role: "android" } }));
  await page.route("**/api/v1/android/scopes", (route) => route.fulfill({
    json: { project_id: "fixture", session_id: "qa" },
  }));
  let online = false;
  await page.route("**/qa-sessions/qa/android", (route) => route.fulfill({
    json: {
      application: { package: "inc.nexvary.mq.smoke", version_code: 2 },
      device: online ? { avd_name: "mq-scenario", android_release: "9", api_level: "28" } : null,
      device_status: online ? "online" : "unavailable", device_checked_at: 1796821200,
      worker: "ready", scenarios: ["review"], runs: [],
    },
  }));
  await page.goto("/");
  const start = page.getByRole("button", { name: en.androidStart, exact: true });
  await expect(page.getByText(en.androidDeviceOffline, { exact: false })).toBeVisible();
  await expect(start).toBeDisabled();
  online = true;
  await page.clock.fastForward(5100);
  await expect(page.getByText(en.androidDeviceOnline, { exact: false })).toBeVisible();
  await expect(page.getByText("mq-scenario", { exact: false })).toBeVisible();
  await expect(start).toBeEnabled();
  online = false;
  await page.clock.fastForward(5100);
  await expect(page.getByText(en.androidDeviceOffline, { exact: false })).toBeVisible();
  await expect(start).toBeDisabled();
});
