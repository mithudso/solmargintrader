/** Optional smoke test against the complete, locally generated paper monitor. */
"use strict";

const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

const counts = { walk: 136, grid: 29 };
const total = counts.walk + counts.grid;

async function checkLayout(page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  assert.ok(overflow <= 1, `Document exceeds the viewport by ${overflow}px`);
}

async function checkSorting(page) {
  const orders = [];
  for (let i = 0; i < 2; i++) {
    await page.locator('[data-sort="net"]').click();
    const net = await page
      .locator("#rows td[data-net]")
      .evaluateAll((cells) => cells.map((cell) => Number.parseFloat(cell.dataset.net)));
    assert.equal(net.length, total);
    assert.ok(net.every(Number.isFinite));
    const direction = Math.sign(net.at(-1) - net[0]);
    assert.ok(direction, "A populated snapshot must have distinct account values");
    assert.deepEqual(
      net,
      [...net].sort((a, b) => direction * (a - b)),
    );
    orders.push(direction);
  }
  assert.equal(orders[0], -orders[1], "Successive clicks should reverse the order");
}

async function checkMonitor(browser, url, width) {
  const page = await browser.newPage({
    viewport: { width, height: 860 },
    offline: true,
    serviceWorkers: "block",
  });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("request", (request) => {
    if (!request.url().startsWith("file:")) errors.push("Non-file request");
  });
  page.on("websocket", () => errors.push("WebSocket opened"));

  await page.goto(url);
  const rows = page.locator("#rows tr[data-id]");
  await rows.first().waitFor();
  await checkLayout(page);
  const ids = await rows.evaluateAll((items) => items.map((row) => row.dataset.id));
  assert.equal(ids.length, total);
  assert.equal(new Set(ids).size, total);
  const auto = page.locator("#auto");
  assert.equal(await auto.getAttribute("aria-pressed"), "true");
  await auto.click();
  assert.equal(await auto.getAttribute("aria-pressed"), "false");
  assert.equal(await page.locator("#descriptions").getAttribute("aria-pressed"), "true");
  assert.equal(await page.locator("#rows .brief:visible").count(), total);
  assert.equal(
    await page
      .locator("#rows .brief")
      .evaluateAll((briefs) => briefs.every((b) => b.textContent.trim().length > 0)),
    true,
  );
  await checkLayout(page);
  await page.fill("#query", "168 consecutive");
  assert.equal(await rows.count(), 12, "Trend and combined grids under both execution models");
  await page.locator('[data-id="combined-forward-BCH-stress-g25-s81"] button').click();
  assert.match(await page.innerText("#guide"), /0\.25% spacing/);
  assert.match(await page.innerText("#guide"), /0\.81% above entry/);
  assert.match(await page.innerText("#guide"), /30 cycles/);
  assert.match(await page.innerText("#position"), /168/);
  await page.keyboard.press("Escape");
  await page.click("#reset");
  await page.click("#descriptions");
  assert.equal(await page.locator("#rows .brief:visible").count(), 0);
  if (width >= 1024) await checkSorting(page);
  await page.locator("#theme").click();
  await page.locator('[data-plot="activity"]').click();
  const chart = page.locator("#chart");
  await chart.focus();
  await page.keyboard.press("ArrowLeft");
  assert.match(await chart.locator("output").textContent(), /fills/);
  await page.locator('[data-plot="range"]').click();

  for (const study of ["grid", "walk"]) {
    await page.locator(`[data-scope="${study}"]`).click();
    assert.equal(await rows.count(), counts[study]);
    assert.equal(await page.locator(`#rows tr[data-study="${study}"]`).count(), counts[study]);
    if (study === "grid") {
      await page.selectOption("#model", "stress");
      assert.equal(await rows.count(), 14);
      await page.locator("#reset").click();
    }
  }
  const query = page.locator("#query");
  const id = "turnover:basket";
  await query.fill(id);
  const basket = page.locator(`#rows tr[data-id="${id}"]`);
  const detail = page.locator("dialog#detail");
  await basket.locator("button").first().click();
  await detail.waitFor();
  assert.ok((await detail.innerText()).includes(id));
  assert.match(await page.innerText("#guide"), /split 98%/);
  assert.match(await page.innerText("#guide"), /32\.67%/);
  assert.equal(await page.locator("#guide dd").count(), 6);
  assert.ok((await page.innerText("#position")).trim());
  assert.ok(await detail.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
  if (width <= 900) {
    await page.click('[data-pane="results"]');
    assert.ok(await page.locator("#line svg").isVisible());
    await page.click('[data-pane="rules"]');
    assert.ok(await page.locator("#guide").isVisible());
  }
  await checkLayout(page);
  await page.keyboard.press("Escape");
  await detail.waitFor({ state: "hidden" });

  const version = await page.locator("#rows").getAttribute("data-version");
  await page.locator("#reload").click();
  await page.waitForFunction(
    (previous) => Number(document.querySelector("#rows").dataset.version) > previous,
    Number(version),
  );
  assert.equal(await query.inputValue(), id);
  assert.equal(await rows.count(), 1);
  await basket.waitFor();
  await page.reload();
  await basket.waitFor();
  assert.equal(await query.inputValue(), id);
  assert.equal(await rows.count(), 1);
  await query.clear();
  assert.equal(await rows.count(), counts.walk);
  await page.locator('[data-scope="all"]').click();
  assert.equal(await rows.count(), total);
  // Mutate just this isolated tab, never the paper ledgers or the local snapshot.
  await page.evaluate(() => {
    data.walk.service = { state: "error", label: "Walk stopped" };
    data.grid.rows = [];
    data.grid.state = "unavailable";
    render();
  });
  assert.equal(await rows.count(), counts.walk);
  assert.match(await page.locator("#walkCard").innerText(), /Walk stopped/);
  assert.match(await page.locator("#gridCard").innerText(), /Unavailable/);
  await page.evaluate(() => {
    data.generated -= 190;
    status();
  });
  assert.equal(await page.locator("#alert").isVisible(), true);
  await page.locator("#reload").click();
  await page.locator('#rows tr[data-study="grid"]').first().waitFor();
  assert.equal(await rows.count(), total);
  await checkLayout(page);
  await page.close();
  assert.deepEqual(errors, []);
  console.log(`PASS ${width}px · ${total} accounts · study filters, search, details and offline refresh`);
}

async function main() {
  assert.equal(process.argv.length, 3, "Pass the generated monitor HTML path");
  const url = pathToFileURL(process.argv[2]).href;
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    for (const width of [1366, 375]) await checkMonitor(browser, url, width);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
