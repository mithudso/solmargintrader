import editions from './journal-data.json' with { type: 'json' };

const origin = 'https://oraclebot.io';
const categories = ['Research', 'Strategy', 'Intelligence'];
const caution = 'These studies use historical observations or simulations. Results depend on the dates, costs and assumptions shown. They do not predict returns or recommend a trade.';
const escape = value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
  .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
const pathFor = paper => `/research/${paper.slug}/`;
const iso = paper => new Date(paper.at).toISOString();
const day = paper => iso(paper).slice(0, 10);
const dateFormat = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', dateStyle: 'long' });
const dateLabel = paper => `<time datetime="${iso(paper)}">${dateFormat.format(paper.at)}</time>`;
const pdf = paper => paper.pdf ? `<a href="/papers/${paper.slug}.pdf">Full paper (PDF)</a>` : '';
const link = paper => `<a href="${pathFor(paper)}">${escape(paper.title)}</a>`;
const byline = paper => `<div class="byline"><span>${paper.category}</span> ${dateLabel(paper)} ${pdf(paper)}</div>`;
const markdownLink = paper => `- [${paper.title}](${origin}/research/${paper.slug}.md) · ${day(paper)} · ${paper.category}`;

function page(content, paper) {
  const title = paper ? paper.title : 'Research journal';
  const description = paper ? paper.summary : 'Historical tests, trading strategies and market intelligence from Oraclebot.';
  const canonical = paper ? pathFor(paper) : '/research/';
  const markdown = paper ? `/research/${paper.slug}.md` : '/research/index.md';
  return `<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escape(title)} · Oraclebot</title>
<meta name="description" content="${escape(description)}">
<link rel="canonical" href="${origin}${canonical}">
<link rel="alternate" type="text/markdown" href="${markdown}">
<link rel="alternate" type="application/rss+xml" title="Oraclebot research journal" href="/research/feed.xml">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/journal.css">
</head><body>
<header><a class="brand" href="/"><img alt="" src="/favicon.svg" width="32" height="32">Oraclebot</a>
<nav aria-label="Journal"><a href="/research/">Journal</a><a href="/#research">Library</a><a href="/research/feed.xml">RSS</a></nav></header>
<main>${content}</main>
<footer><p>${caution}</p><nav aria-label="Resources"><a href="/research/">All papers</a><a href="${markdown}">Markdown</a><a href="/#research">Research library</a></nav></footer>
</body></html>`;
}

function contents(published, next, filter) {
  const active = categories.find(name => name.toLowerCase() === filter);
  const shown = active ? published.filter(paper => paper.category === active) : published;
  const [latest, ...others] = shown;
  const tabs = ['All', ...categories].map(name => {
    const count = name === 'All' ? published.length : published.filter(paper => paper.category === name).length;
    if (!count && name !== active) return '';
    const href = name === 'All' ? '/research/' : `/research/?category=${name.toLowerCase()}`;
    return `<a href="${href}"${name === (active || 'All') ? ' aria-current="page"' : ''}>${name} <span>${count}</span></a>`;
  }).join('');
  return page(`<section class="masthead">
<div><h1>Research journal</h1><p>What happened when we tested a trading idea, how we measured it and where the evidence runs out.</p></div>
${next ? `<aside>Next paper<br><b>${dateLabel(next)}</b><br>9 a.m. New York time</aside>` : ''}
</section>
<nav class="tabs" aria-label="Filter papers">${tabs}</nav>
${latest ? `<article class="feature">${byline(latest)}<h2>${link(latest)}</h2><p>${escape(latest.summary)}</p>
<a class="read" href="${pathFor(latest)}">Read the paper <span aria-hidden="true">→</span></a></article>` : '<p>No papers in this category yet.</p>'}
${others.length ? `<section class="archive"><h2>Earlier papers</h2>
${others.map((paper, i) => `<article>${byline(paper)}<h3>${link(paper)}</h3>${i < 5 ? `<p>${escape(paper.summary)}</p>` : ''}</article>`).join('')}
</section>` : ''}`);
}

function article(paper, older) {
  const sources = paper.sources.map(({ name, url }) =>
    url ? `<li><a href="${escape(url)}">${escape(name)}</a></li>` : `<li>${escape(name)}</li>`
  ).join('');
  return page(`<article class="paper"><a class="back" href="/research/">← All papers</a>
${byline(paper)}${paper.html}
<section class="sources"><h2>Study records</h2>
${paper.archiveNote ? `<p>${escape(paper.archiveNote)}</p>` : ''}
${sources ? `<details${paper.sources.length < 4 ? ' open' : ''}><summary>Original material (${paper.sources.length})</summary><ul>${sources}</ul></details>` : ''}
</section>
${older ? `<aside>Previous paper<br>${link(older)}</aside>` : ''}</article>`, paper);
}

function articleMarkdown(paper) {
  const refs = paper.sources.map(({ name, url }) => url ? `- [${name}](${url})` : `- ${name}`).join('\n');
  return [paper.markdown, '## Study records', paper.archiveNote, refs,
    paper.pdf && `[Full paper (PDF)](${origin}/papers/${paper.slug}.pdf)`,
    `${day(paper)} · ${paper.category} · [Oraclebot research journal](${origin}/research/)`, caution].filter(Boolean).join('\n\n') + '\n';
}

function rss(published) {
  const items = published.slice(0, 30).map(paper => {
    const url = origin + pathFor(paper);
    return `<item><guid>${url}</guid><title>${escape(paper.title)}</title><link>${url}</link>
<pubDate>${new Date(paper.at).toUTCString()}</pubDate><category>${paper.category}</category>
<description>${escape(paper.summary)}</description></item>`;
  });
  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Oraclebot research journal</title><link>${origin}/research/</link>
<description>Research, strategy and market intelligence from Oraclebot.</description>
${items.join('\n')}</channel></rss>`;
}

async function discovery(env, path, published) {
  // Fetch the static baseline without client ranges, conditions or query parameters.
  const base = await env.ASSETS.fetch(new Request(origin + path));
  if (base.status !== 200) return base;
  const text = await base.text();
  if (path === '/sitemap.xml') {
    const urls = published.map(paper => `  <url><loc>${origin}${pathFor(paper)}</loc></url>`);
    return text.replace('</urlset>', urls.join('\n') + '\n</urlset>');
  }
  const items = published.map(path === '/llms.txt' ? markdownLink : articleMarkdown);
  return `${text.trimEnd()}\n\n## Journal editions\n\n${items.join('\n\n')}\n`;
}

// Only the server clock controls publication. No mutable cursor, daily job or login is required.
export async function journal(request, env, now = Date.now()) {
  const url = new URL(request.url);
  const path = url.pathname;
  const index = ['/research', '/research/', '/research/index.html', '/research/index.md'].includes(path);
  const feed = path === '/research/feed.xml';
  const listing = ['/sitemap.xml', '/llms.txt', '/llms-full.txt'].includes(path);
  const match = /^\/research\/([a-z0-9-]+)(\.md|\/?)$/.exec(path);
  if (!index && !feed && !listing && !match) return null;
  const headers = { 'Cache-Control': 'no-store', 'Content-Type': 'text/html; charset=utf-8' };
  const respond = (body, status = 200) => new Response(request.method === 'HEAD' ? null : body, { status, headers });
  if (!['GET', 'HEAD'].includes(request.method)) {
    headers.Allow = 'GET, HEAD';
    return respond('Method not allowed', 405);
  }
  if (path.endsWith('.md') || path.endsWith('.txt')) {
    headers['Content-Type'] = 'text/markdown; charset=utf-8';
    headers['X-Robots-Tag'] = 'noindex';
  }
  const published = editions.filter(paper => paper.at <= now).reverse();
  if (listing) {
    if (!env.ASSETS) return respond('Not found', 404);
    if (path === '/sitemap.xml') headers['Content-Type'] = 'application/xml; charset=utf-8';
    const result = await discovery(env, path, published);
    return result instanceof Response ? result : respond(result);
  }
  if (feed) {
    headers['Content-Type'] = 'application/rss+xml; charset=utf-8';
    return respond(rss(published));
  }
  if (index) {
    if (path.endsWith('.md')) {
      return respond(`# Oraclebot research journal\n\n${caution}\n\n${published.map(markdownLink).join('\n')}\n\n[Research library](${origin}/#research)\n`);
    }
    return respond(contents(published, editions[published.length], url.searchParams.get('category')));
  }
  const i = published.findIndex(paper => paper.slug === match[1]);
  if (i < 0) return respond('Not found', 404);
  return respond(match[2] === '.md' ? articleMarkdown(published[i]) : article(published[i], published[i + 1]));
}
