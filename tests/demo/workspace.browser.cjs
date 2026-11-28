// Optional real-browser acceptance. Run against a loopback preview only.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright-core");

const preview = new URL(process.env.UI_PREVIEW || "http://127.0.0.1:8191/");
assert.equal(preview.hostname, "127.0.0.1");
const screenshots = process.env.UI_SCREENSHOTS;
if (screenshots) fs.mkdirSync(screenshots, { recursive: true });
const sections = ["overview", "workbench", "schema", "security", "evaluation", "docs"];
const records = ["pruned-success", "security-block", "full-success"];

async function shot(page, name) {
  if (screenshots) {
    await page.screenshot({ path: path.join(screenshots, name + ".png"), animations: "disabled" });
  }
}
async function navigate(page, section) {
  if (await page.locator("#nav-toggle").isVisible()) await page.locator("#nav-toggle").click();
  await page.locator('[data-nav="' + section + '"]').click();
  await page.locator('[data-view="' + section + '"]:visible').waitFor();
}

async function verifyLayouts(browser) {
  const errors = [],
    external = [],
    failures = [];
  for (const width of [1920, 1440, 1280, 1024, 768, 390, 320]) {
    const context = await browser.newContext({
      viewport: { width, height: width < 500 ? 844 : 900 },
      permissions: ["clipboard-read", "clipboard-write"],
      reducedMotion: "reduce",
    });
    await context.route("**/*", (route) => {
      if (new URL(route.request().url()).origin === preview.origin) return route.continue();
      external.push(route.request().url());
      return route.abort();
    });
    const page = await context.newPage();
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") errors.push(msg.text());
    });
    page.on("requestfailed", (req) => failures.push(req.url()));
    page.on("response", (res) => {
      if (res.status() >= 400) failures.push(res.url());
    });
    await page.goto(preview.href);
    assert.equal(await page.locator("[data-view]:visible").getAttribute("data-view"), "overview");
    for (const theme of ["light", "dark"]) {
      if (theme === "dark") {
        await page.locator("#theme").click();
        await page.reload();
        assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
      }
      for (const section of sections) {
        await navigate(page, section);
        if (section === "overview") {
          await page.getByRole("button", { name: "Latency", exact: true }).click();
          assert.equal(await page.locator("#plot-latency").isVisible(), true);
          await page.getByRole("button", { name: "Accuracy", exact: true }).click();
        }
        if (section === "schema") {
          const search = page.locator("#schema-search");
          await search.fill("customer_id");
          assert.ok((await page.locator(".schema-table:visible").count()) > 0);
          await search.fill("absent fixture table");
          assert.equal(await page.locator(".schema-table:visible").count(), 0);
          await search.fill("customers");
          const customer = page
            .locator("details")
            .filter({ has: page.locator("summary b", { hasText: /^customers$/ }) });
          await customer.locator("summary").click();
          assert.match(await customer.innerText(), /territories.id/);
          if (width === 1440 && theme === "light") await shot(page, "schema");
          await search.fill("");
          await customer.locator("summary").click();
        }
        if (section === "workbench") {
          for (const id of records) {
            await page.locator('button[data-session="' + id + '"]').click();
            await page.waitForFunction(
              (expected) => document.querySelector("#session-id").textContent === "Session: " + expected,
              id,
            );
            const saved = JSON.parse(fs.readFileSync("recordings/" + id + ".json"));
            assert.equal(await page.locator("#candidate").textContent(), saved.candidate_sql);
            assert.equal(await page.locator("#result-table tbody tr").count(), saved.rows.length);
            assert.equal(await page.locator("#copy-safe").isDisabled(), !saved.final_safe_sql);
            if (!saved.executed)
              assert.match(
                await page.locator("#validation-detail").innerText(),
                new RegExp(saved.violations[0].code),
              );
          }
          await page.locator('[data-session="pruned-success"]').click();
          await page.locator("#tab-rows").focus();
          await page.keyboard.press("ArrowRight");
          assert.equal(await page.locator("#panel-sql").isVisible(), true);
          await page.locator('[data-copy="candidate"]').click();
          assert.equal(
            await page.evaluate(() => navigator.clipboard.readText()),
            await page.locator("#candidate").textContent(),
          );
          await page.evaluate(() => window.scrollTo(0, 0));
          if (width === 1440 || width === 390)
            await shot(page, (width === 390 ? "mobile-" : "") + "workbench-" + theme);
          if (width === 1440) {
            await page.locator("#panel-sql").scrollIntoViewIfNeeded();
            await shot(page, "sql-" + theme);
          }
        }
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        assert.ok(overflow <= 0, section + " / " + width + " / " + theme + " overflow " + overflow);
        if ((width === 1440 || width === 390) && section === "overview")
          await shot(page, (width === 390 ? "mobile-" : "") + "overview-" + theme);
        if (width === 1440 && theme === "light" && ["security", "evaluation", "docs"].includes(section))
          await shot(page, section);
      }
    }
    if (width === 390) {
      await page.locator("#nav-toggle").click();
      await page.keyboard.press("Escape");
      assert.equal(await page.locator("#nav-toggle").getAttribute("aria-expanded"), "false");
    }
    await context.close();
  }
  assert.deepEqual({ errors, external, failures }, { errors: [], external: [], failures: [] });
}

async function verifyLiveFixture(browser) {
  if (!process.env.UI_LIVE_FIXTURE) return;
  const fixture = new URL(process.env.UI_LIVE_FIXTURE);
  assert.equal(fixture.hostname, "127.0.0.1");
  const page = await browser.newPage({ viewport: { width: 320, height: 844 } });
  const errors = [];
  page.on("pageerror", (err) => errors.push(err.message));
  let attempts = 0,
    deny = false,
    release;
  const paused = new Promise((resolve) => {
    release = resolve;
  });
  const code = "private-test-" + "x".repeat(32);
  const question = "Count synthetic customers";
  const hostile = "<img src=x onerror=alert(1)>";
  await page.route("**/*", async (route) => {
    const req = route.request(),
      url = new URL(req.url());
    if (url.origin === fixture.origin) return route.continue();
    if (url.href === "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit") {
      return route.fulfill({
        contentType: "application/javascript",
        body: `let ok;
          window.turnstile = {
            render: (selector, options) => {
              const box = document.createElement("div");
              box.dataset.size = options.size;
              box.style.width = options.size === "compact" ? "150px" : "300px";
              box.style.height = "65px";
              document.querySelector(selector).append(box);
              ok = options.callback;
              ok("mock-token");
              return 1;
            },
            reset: () => ok("mock-token"),
          };`,
      });
    }
    assert.equal(url.href, "https://ui-fixture.onrender.com/v1/query");
    const headers = {
      "Access-Control-Allow-Origin": fixture.origin,
      "Access-Control-Allow-Headers": "Authorization,Content-Type",
    };
    if (req.method() === "OPTIONS") return route.fulfill({ headers, status: 204 });
    assert.equal(req.method(), "POST");
    assert.equal(req.headers().authorization, "Bearer " + code);
    assert.deepEqual(req.postDataJSON(), { question, turnstile_token: "mock-token" });
    attempts++;
    await paused;
    return route.fulfill({
      headers,
      contentType: "application/json",
      status: deny ? 403 : 200,
      body: JSON.stringify(
        deny
          ? { code: "security_rejected" }
          : {
              candidate_sql: hostile,
              safe_sql: "SELECT 120",
              rows: [[hostile]],
              columns: ["count"],
              retries_used: 0,
              truncated: false,
              validation: { accepted: true, violations: [] },
            },
      ),
    });
  });
  await page.goto(fixture.href + "#workbench");
  const config = await page.evaluate(() => window.TEXT2SQL_ONLINE);
  assert.deepEqual(config, {
    api_base: "https://ui-fixture.onrender.com",
    turnstile_site_key: "public-fixture",
  });
  await page.locator("#open-live").click();
  await page.locator('#challenge [data-size="compact"]').waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.locator("#live-access").fill(code);
  await page.locator("#live-question").fill(question);
  await page.locator("#live-consent").check();
  await page.locator("#submit-live").click();
  await page.locator('#live-form[aria-busy="true"]').waitFor();
  assert.equal(await page.locator("#submit-live").isDisabled(), true);
  release();
  await page.locator("#live-output:visible").waitFor();
  assert.equal(await page.locator("#live-rows td").innerText(), hostile);
  assert.equal(await page.locator("#live-candidate").textContent(), hostile);
  assert.equal(await page.locator("#live-output img").count(), 0);
  assert.equal(await page.locator("#live-access").inputValue(), "");
  assert.equal(await page.locator("#live-result").isVisible(), false);
  deny = true;
  await page.locator("#live-access").fill(code);
  await page.locator("#submit-live").click();
  await page.waitForFunction(() => document.querySelector("#live-status").textContent.includes("rejected"));
  assert.equal(await page.locator("#live-output").isVisible(), false);
  await page.locator("#choose-recorded").click();
  assert.equal(await page.locator("#recorded-pane").isVisible(), true);
  assert.equal(attempts, 2);
  assert.deepEqual(errors, []);
  await page.close();
}
(async () => {
  const browser = await chromium.launch();
  try {
    await verifyLayouts(browser);
    console.log(
      "PASS · 84 section/theme/width checks, recording contracts, clipboard, keyboard and offline isolation.",
    );
    await verifyLiveFixture(browser);
    if (process.env.UI_LIVE_FIXTURE)
      console.log("PASS · mocked live loading, success, denial, credential clearing and recorded fallback.");
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
