/** Preview both sides of a release in an isolated browser. No preview endpoint on the site. */
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import editions from '../src/journal-data.json' with { type: 'json' };
import { journal } from '../src/journal.js';

const first = editions.find(paper => !paper.pdf);
const end = editions.at(-1).at;
const origin = 'https://oraclebot.io';
const browser = await chromium.launch({ headless: true, ...(process.env.CHROME ? { executablePath: process.env.CHROME } : {}) });
try {
  for (const width of [375, 1200]) {
    const page = await browser.newPage({ viewport: { width, height: 940 } });
    let time = first.at - 1;
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      assert.equal(url.origin, origin);
      if (url.pathname === '/journal.css' || url.pathname === '/favicon.svg') {
        return route.fulfill({
          contentType: url.pathname.endsWith('.css') ? 'text/css' : 'image/svg+xml',
          body: await readFile(new URL(`../public${url.pathname}`, import.meta.url)),
        });
      }
      const response = await journal(new Request(url), {}, time);
      return route.fulfill({ status: response.status, headers: Object.fromEntries(response.headers), body: await response.text() });
    });
    const check = async name => {
      assert.equal(await page.locator('h1').count(), 1);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${name} at ${width}px`);
      if (process.env.JOURNAL_PREVIEW) await page.screenshot({ path: `${process.env.JOURNAL_PREVIEW}/${name}-${width}.png` });
    };
    await page.goto(origin + '/research/');
    assert.equal(await page.locator('article').count(), 2);
    assert.equal(await page.locator('[href$=".pdf"]').count(), 2);
    await check('before');
    time = first.at;
    await page.reload();
    assert.equal(await page.locator('.feature h2').textContent(), first.title);
    await check('released');
    await page.locator('.read').click();
    assert.equal(await page.locator('h1').textContent(), first.title);
    await check('article');
    time = end;
    await page.locator('.back').click();
    assert.equal(await page.locator('article').count(), editions.length);
    await page.locator('[href="/research/?category=strategy"]').click();
    assert.equal(await page.locator('article').count(), editions.filter(p => p.category === 'Strategy').length);
    await check('strategy');
    await page.close();
  }
  console.log('Journal released on time, linked to the article and filtered on phone and desktop.');
} finally {
  await browser.close();
}
