import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

import editions from '../src/journal-data.json' with { type: 'json' };
import { journal } from '../src/journal.js';
import worker from '../src/worker.js';

const site = 'https://oraclebot.io';
const first = editions.find(paper => !paper.pdf);
const last = editions.at(-1);
const env = {
  APP_ORIGIN: site,
  ASSETS: {
    async fetch(request) {
      const path = new URL(request.url).pathname;
      if (!['/llms.txt', '/llms-full.txt', '/sitemap.xml', '/research/manifest.json'].includes(path)) {
        return new Response('Not found', { status: 404 });
      }
      assert.equal(request.headers.get('Range'), null);
      return new Response(await readFile(new URL(`../public${path}`, import.meta.url)));
    },
  },
};
const req = (path, init) => new Request(site + path, init);
const read = (path, at, init) => journal(req(path, init), env, at);
const text = async (path, at) => (await read(path, at)).text();

test('each edition opens on its own New York morning, never from a client date', async () => {
  const fmt = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', hourCycle: 'h23', hour: '2-digit', minute: '2-digit' });
  const dates = new Set();
  for (const paper of editions) {
    const { slug, at } = paper;
    const date = new Date(at).toISOString().slice(0, 10);
    assert.ok(!dates.has(date));
    dates.add(date);
    assert.equal(fmt.format(at), '09:00');
    for (const suffix of ['', '/', '.md']) {
      const path = `/research/${slug}${suffix}`;
      const held = await read(path + '?now=2099-01-01&preview=1', at - 1, { headers: { Date: 'Fri, 01 Jan 2099 00:00:00 GMT' } });
      assert.equal(held.status, 404);
      assert.equal(held.headers.get('Cache-Control'), 'no-store');
      assert.equal(await held.text(), 'Not found');
      const opened = await read(path, at);
      assert.equal(opened.status, 200);
      assert.equal(opened.headers.get('Cache-Control'), 'no-store');
      const body = await opened.text();
      if (suffix === '.md') {
        assert.ok(body.includes(paper.markdown));
        assert.equal(opened.headers.get('X-Robots-Tag'), 'noindex');
      } else {
        assert.ok(body.includes(paper.html));
        assert.ok(!body.includes('<script'));
        assert.ok(!body.includes(' style='));
      }
    }
  }
});

test('journal, direct links, RSS, search and Markdown use the same cutoff', async () => {
  for (const path of ['/research', '/research/', '/research/index.html', '/research/index.md', '/research/feed.xml', '/llms.txt', '/llms-full.txt', '/sitemap.xml']) {
    const before = await text(path, first.at - 1);
    const after = await text(path, first.at);
    const marker = path === '/llms-full.txt' ? first.markdown : `/research/${first.slug}`;
    assert.ok(!before.includes(marker), path);
    assert.ok(after.includes(marker), path);
    assert.ok(!after.includes(last.slug) && !after.includes(last.markdown), path);
    assert.ok(before.includes('hype-strategies-patterns-levels') && before.includes('zec-two-bar-reversal'), path);
  }
  const index = await text('/research/', first.at - 1);
  for (const paper of editions.filter(paper => paper.pdf)) assert.ok(index.includes(`/papers/${paper.slug}.pdf`));
  assert.ok(index.includes('Next paper'));
  assert.equal((await read(`/research/${first.slug}/`, first.at - 1, { method: 'HEAD' })).status, 404);
  const head = await read(`/research/${first.slug}.md`, first.at, { method: 'HEAD' });
  assert.equal(head.status, 200);
  assert.equal(await head.text(), '');
  assert.equal((await read('/research/', first.at, { method: 'POST' })).status, 405);
  const sitemap = await read('/sitemap.xml', first.at, { headers: { Range: 'bytes=0-1' } });
  assert.ok((await sitemap.text()).endsWith('</urlset>\n'));
});

test('the final release ends the series, with no duplicates or empty days', async () => {
  const all = await text('/research/', last.at);
  assert.equal(all, await text('/research/', last.at + 366 * 86400000));
  assert.ok(!all.includes('Next paper'));
  assert.equal((all.match(/<article\b/g) || []).length, editions.length);
  for (const category of ['Research', 'Strategy', 'Intelligence']) {
    const filtered = await text('/research/?category=' + category.toLowerCase(), last.at);
    for (const paper of editions) assert.equal(filtered.includes(`href="/research/${paper.slug}/"`), paper.category === category);
  }
  const feed = await text('/research/feed.xml', last.at);
  assert.equal((feed.match(/<item>/g) || []).length, Math.min(30, editions.length));
  assert.ok(feed.includes(last.slug));
});

test('the public Worker preserves security headers, legacy assets and missing routes', async () => {
  const response = await worker.fetch(req('/research/'), env);
  assert.equal(response.status, 200);
  assert.ok(response.headers.has('Content-Security-Policy'));
  assert.ok((await response.text()).includes('Research journal'));
  const archive = await worker.fetch(req('/research/manifest.json'), env);
  assert.equal(archive.headers.get('X-Robots-Tag'), 'noindex');
  assert.ok((await archive.json()).articleCount > 0);
  for (const path of ['/research/unlisted/', '/journal-data.json', '/research/schedule.json', '/papers/never.md']) {
    assert.equal((await worker.fetch(req(path), env)).status, 404);
  }
});
