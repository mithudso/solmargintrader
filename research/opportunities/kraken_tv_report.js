"use strict";

const $ = (id) => document.getElementById(id);
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const count = new Intl.NumberFormat("en-US");
const cash = (n) => usd.format(n);
const pct = (n) => (n == null ? "—" : (n > 0 ? "+" : "") + n.toFixed(2) + "%");
const tone = (n) => (n > 0 ? "pos" : n < 0 ? "neg" : "");
const median = (values) => {
  if (!values.length) return null;
  values.sort((a, b) => a - b);
  return (values[(values.length - 1) >> 1] + values[values.length >> 1]) / 2;
};
const source = {
  community: "Community",
  everget: "Everget port",
  order_port: "Order port",
  article_proxy: "Article proxy",
  indicator_proxy: "Indicator proxy",
  benchmark: "Benchmark",
  archive: "Archive",
  removed: "Removed",
};
const kinds = { strategy: "Strategy", indicator: "Indicator", control: "Control", other: "Other" };
const explanations = {
  maker:
    "Post-only limits 0.15% away from the prior close. Price must move more than 0.05% through the limit. Fills are capped at 1% of daily volume.",
  stress:
    "Post-only limits 0.15% away from the prior close. Require more than 0.20% penetration. Cap each fill at 0.1% of daily volume and half the original size, rounded up.",
  taker:
    "Execute at the next daily open with 0.05% adverse slippage per fill, plus the modeled Pro taker fee.",
  app: "Simulated manual Kraken+ instant trade at the next open with 0.50% adverse spread. The first $10,000 each UTC month is covered. Model 1% on excess volume or a prorated $2 charge for trades under $200. The existing subscription cost is excluded.",
};
const labels = Object.fromEntries(Array.from($("model").options, (opt) => [opt.value, opt.text]));
const modelNames = Object.keys(labels);
const resultColumns = [
  ["title", "Rule"],
  ["coin", "Market", "phone-hide"],
  ["nofee_pct", "No fee"],
  ["ret_pct", "Net"],
  ["fees", "Fees", "phone-hide"],
  ["drag", "Fee impact", "secondary"],
  ["fills", "Fills", "narrow-hide"],
  ["max_dd_pct", "Drawdown", "secondary"],
  ["hold_pct", "Hold", "secondary"],
  ["edge", "vs hold", "narrow-hide"],
];
const coverageColumns = [
  ["title", "Source"],
  ["coin", "Market", "phone-hide"],
  ["kind", "Type", "narrow-hide"],
  ["basis", "Basis", "secondary"],
  ["state", "Status"],
  ["note", "Details", "phone-hide"],
];
let coverage = [],
  scenarios = {},
  visible = [],
  catalog = false;
let sort = "ret_pct",
  descending = true,
  offset = 0;
const pageSize = 40;

function setOptions(id, pairs) {
  $(id).replaceChildren(...pairs.map(([value, label]) => new Option(label, value)));
}
function stateOf(row) {
  if (row.reason) return "Unavailable";
  if (row.flag) return "Flagged";
  if (row.kind === "control") return "Benchmark";
  return row.tested ? "Evaluated" : "No account";
}
function group(account) {
  if (account.meta.flag) return "Flagged";
  if (account.meta.kind === "control") return "Benchmark";
  if (!account.fills) return "No fills";
  return account.eligible === 1 ? "Comparable" : "Excluded";
}
function init(data) {
  coverage = data.coverage;
  coverage.forEach((row, i) => {
    row.index = i;

    row.search = [
      row.title,
      row.id,
      row.rule,
      row.coin,
      row.reason,
      row.flag,
      row.url,
      source[row.basis],
      row.kind,
    ]
      .join(" ")
      .toLowerCase();
  });
  for (const [idx, period, model, ...values] of data.accounts) {
    const meta = coverage[idx];
    meta.tested = true;
    const row = { meta };
    data.fields.forEach((key, i) => (row[key] = values[i]));
    row.edge = row.ret_pct - row.hold_pct;
    row.drag = row.nofee_pct - row.ret_pct;
    row.state = group(row);
    const bucket = (scenarios[period + model] ??= []);
    bucket[idx] = row;
  }
  for (const row of coverage) {
    row.state = stateOf(row);
    row.note = row.reason || row.flag || row.rule;
  }
  const options = (id, first, dictionary = {}) => {
    const values = [...new Set(coverage.map((row) => row[id]).filter(Boolean))].sort();
    setOptions(id, [["", first], ...values.map((v) => [v, dictionary[v] || v])]);
  };
  options("coin", "All markets");
  options("kind", "All types", kinds);
  options("basis", "All sources", source);
  $("loading").hidden = true;
  $("study").hidden = false;
  switchView(false);
}
function scenario(model = $("model").value) {
  return scenarios[$("window").value + model] || [];
}
function switchView(toCatalog) {
  catalog = toCatalog;
  $("results").setAttribute("aria-pressed", String(!catalog));
  $("coverage").setAttribute("aria-pressed", String(catalog));
  for (const id of ["window", "model"]) $(id).parentElement.hidden = catalog;
  const states = catalog
    ? ["Evaluated", "Flagged", "Unavailable", "Benchmark", "No account"]
    : ["Comparable", "Fee reversal", "Beat both", "Flagged", "No fills", "Benchmark", "Excluded"];
  setOptions("status", [["", "All records"], ...states.map((s) => [s, s])]);
  const columns = catalog ? coverageColumns : resultColumns;
  setOptions("sort", columns);
  sort = catalog ? "title" : "ret_pct";
  descending = !catalog;
  $("sort").value = sort;
  refresh();
}
function metric(label, value, caption, cls) {
  const box = node("div", undefined, "metric");
  box.append(node("span", label), node("strong", value, cls), node("small", caption));
  $("metrics").append(box);
  return box;
}
const lostGain = (x) => x.nofee_pct > 0 && x.ret_pct <= 0;
const beatBoth = (x) => x.edge > 0 && x.ret_pct > 0;
function summarize() {
  $("metrics").replaceChildren();
  if (catalog) {
    const ids = new Set(visible.map((x) => x.id));
    const total = (s) => count.format(visible.filter((r) => r.state === s).length);
    metric("Distinct IDs", count.format(ids.size), "In this selection");
    metric("Evaluated", total("Evaluated"), "Source and market records");
    metric("Flagged", total("Flagged"), "Excluded from comparisons", "warn");
    metric("Unavailable", total("Unavailable"), "Open a row for the reason");
    $("caption").textContent =
      "Coverage includes the available collections and archived references. Blank markets apply to a whole source. This is a partial inventory of TradingView.";
    return;
  }
  const pool = visible.filter((row) => row.state === "Comparable");
  const n = pool.length;
  const wins = pool.filter((x) => x.ret_pct > 0).length;
  const turned = pool.filter(lostGain).length;
  const beats = pool.filter(beatBoth).length;
  const net = median(pool.map((x) => x.ret_pct));
  const total = count.format(n);
  const share = (v) => (n ? ((100 * v) / n).toFixed(1) + "%" : "—");
  const box = metric(
    "Profitable after fees",
    share(wins),
    count.format(wins) + " of " + total + " comparable accounts",
  );
  const bar = node("div", undefined, "bar");
  bar.setAttribute("aria-hidden", "true");
  for (const v of [wins, turned]) {
    const segment = node("i");
    segment.style.width = n ? (100 * v) / n + "%" : "0";
    bar.append(segment);
  }
  box.append(bar);
  metric(
    "Gain erased by fees",
    n ? count.format(turned) : "—",
    "Positive before fees, zero or less after",
    "warn",
  );
  metric(
    "Median net return",
    pct(net),
    n ? cash(median(pool.map((x) => x.fees))) + " median fees" : "No comparable accounts",
    tone(net),
  );
  metric("Beat cash and hold", share(beats), count.format(beats) + " finished above both");
  $("caption").textContent =
    (n
      ? "Summaries require at least five sell fills and no flags. Controls are separate. "
      : "No comparable accounts in this selection. ") +
    "No fee keeps execution costs. Fee impact is the difference from net in percentage points. Hold uses the same model.";
}
function refresh() {
  const search = $("query").value.trim().toLowerCase().split(/\s+/);
  const coin = $("coin").value,
    basis = $("basis").value,
    kind = $("kind").value,
    status = $("status").value;
  visible = (catalog ? coverage : scenario()).filter((row) => {
    const meta = row.meta || row;
    return (
      (!coin || meta.coin === coin || (catalog && !meta.coin)) &&
      (!kind || meta.kind === kind) &&
      (!basis || meta.basis === basis) &&
      (!status ||
        row.state === status ||
        (row.state === "Comparable" &&
          ((status === "Fee reversal" && lostGain(row)) ||
            (status === "Beat both" && beatBoth(row))))) &&
      search.every((token) => meta.search.includes(token))
    );
  });
  summarize();
  order();
}
function order() {
  const value = (row) => row[sort] ?? row.meta?.[sort] ?? "";
  const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  visible.sort((a, b) => {
    if (!catalog && (a.state === "Comparable") !== (b.state === "Comparable")) {
      return a.state === "Comparable" ? -1 : 1;
    }
    return compare(value(a), value(b)) * (descending ? -1 : 1);
  });
  offset = 0;
  $("direction").textContent = descending ? "↓ Descending" : "↑ Ascending";
  $("sort").value = sort;
  $("columns").replaceChildren();
  for (const [key, title, cls] of catalog ? coverageColumns : resultColumns) {
    const th = node("th", undefined, cls);
    th.scope = "col";
    const button = node("button", title + (sort === key ? (descending ? " ↓" : " ↑") : ""));
    if (sort === key) th.setAttribute("aria-sort", descending ? "descending" : "ascending");
    button.onclick = () => {
      chooseSort(key);
      $("columns").querySelector("th[aria-sort] button").focus();
    };
    th.append(button);
    $("columns").append(th);
  }
  page();
}
function chooseSort(key) {
  descending = key === sort ? !descending : !catalog && !["title", "coin"].includes(key);
  sort = key;
  order();
}
function page() {
  const n = visible.length;
  $("count").textContent = count.format(n) + (catalog ? " coverage records" : " accounts");
  $("range").textContent = n
    ? count.format(offset + 1) +
      "–" +
      count.format(Math.min(offset + pageSize, n)) +
      " of " +
      count.format(n)
    : "No matches";
  $("prev").disabled = offset === 0;
  $("next").disabled = offset + pageSize >= n;
  $("rows").replaceChildren();
  if (!n) {
    const empty = node(
      "td",
      "No matches. Try another filter or open Coverage to find missing sources.",
      "note",
    );
    empty.colSpan = (catalog ? coverageColumns : resultColumns).length;
    const tr = node("tr");
    tr.append(empty);
    $("rows").append(tr);
  }
  for (const row of visible.slice(offset, offset + pageSize)) {
    const meta = row.meta || row;
    const comparable = row.state === "Comparable";
    const tr = node("tr");
    tr.dataset.record = meta.index;
    const first = node("td");
    const name = node("button", meta.title || meta.id, "name");
    name.setAttribute("aria-haspopup", "dialog");
    first.append(
      name,
      node(
        "small",
        [
          meta.coin || "All markets",
          kinds[meta.kind] || meta.kind,
          source[meta.basis] || meta.basis,
        ].join(" · "),
      ),
    );
    if (!comparable && !catalog) first.append(node("small", row.state, "warn"));
    tr.append(first, node("td", meta.coin || "—", "phone-hide"));
    if (catalog) {
      tr.append(
        node("td", kinds[row.kind] || row.kind, "narrow-hide"),
        node("td", source[row.basis] || row.basis, "secondary"),
        node("td", row.state, row.flag || row.reason ? "warn" : ""),
        node("td", row.note, "phone-hide note"),
      );
    } else {
      tr.append(
        node("td", pct(row.nofee_pct)),
        node("td", pct(row.ret_pct), comparable ? "strong " + tone(row.ret_pct) : ""),
        node("td", cash(row.fees), "phone-hide"),
        node("td", row.drag.toFixed(2) + " pp", "secondary"),
        node("td", count.format(row.fills), "narrow-hide"),
        node("td", row.max_dd_pct.toFixed(2) + "%", "secondary"),
        node("td", pct(row.hold_pct), "secondary"),
        node("td", row.edge.toFixed(2) + " pp", "narrow-hide"),
      );
    }
    tr.onclick = () => {
      name.focus({ preventScroll: true });
      details(meta);
    };
    $("rows").append(tr);
  }
}

function paragraph(title, text) {
  if (title) $("body").append(node("h3", title));
  $("body").append(node("p", text));
}
function openDialog(title, context) {
  $("name").textContent = title;
  $("context").textContent = context;
  $("body").replaceChildren();
  $("detail").showModal();
  $("detail").scrollTop = 0;
}
function details(meta) {
  const period = $("window").selectedOptions[0].text;
  const model = $("model").value;
  const row = scenario()[meta.index];
  openDialog(
    meta.title || meta.id,
    [
      meta.coin ? meta.coin + "/USD" : "All markets",
      kinds[meta.kind] || meta.kind,
      source[meta.basis] || meta.basis,
    ].join(" · "),
  );
  $("body").append(node("p", meta.id, "source"));
  if (meta.rule) paragraph("Trading rule", meta.rule);
  if (meta.reason) paragraph("Why it was unavailable", meta.reason);
  if (meta.flag)
    $("body").append(node("p", "Excluded from comparison · " + meta.flag, "notice warn"));
  if (row && !meta.flag && row.state !== "Comparable")
    $("body").append(
      node(
        "p",
        (row.state === "Excluded" ? "Fewer than five sell fills" : row.state) +
          " · Outside the comparison",
        "notice warn",
      ),
    );
  if (row) {
    paragraph(period + " · " + labels[model], explanations[model]);
    const dl = node("dl");
    const stat = (label, value, cls) => {
      const pair = node("div");
      pair.append(node("dt", label), node("dd", value, cls));
      dl.append(pair);
    };
    stat("No fee rerun", pct(row.nofee_pct));
    stat("Net return", pct(row.ret_pct), row.state === "Comparable" ? tone(row.ret_pct) : "");
    stat("End equity", cash(row.equity));
    stat("Paid fees", cash(row.fees));
    stat("Same fills before fees", pct(row.gross_pct));
    if (row.limit_at_taker_pct != null)
      stat("Limit rules at taker rates", pct(row.limit_at_taker_pct));
    stat("Max drawdown", row.max_dd_pct.toFixed(2) + "%");
    stat("Buy and hold", pct(row.hold_pct));
    stat("Net minus hold", row.edge.toFixed(2) + " pp");
    stat("Traded value", cash(row.turnover));
    stat("Fills", row.fills + " total");
    stat("Buys / sells", row.buys + " / " + row.sells);
    stat("Partial fills", row.partials);
    stat("Rejected / missed", row.rejects + " / " + row.misses);
    stat("Cash", cash(row.cash));
    stat("Open inventory", cash(row.inventory));
    stat("Fee impact", row.drag.toFixed(2) + " pp");
    stat(
      "Inventory share",
      row.equity ? ((row.inventory * 100) / row.equity).toFixed(2) + "%" : "—",
    );
    stat("Net P&L", cash(row.equity - 2500));
    stat("Peak paid tier", row.fills ? (row.peak_tier ?? "N/A") : "N/A");
    stat("Next tier", row.end_tier ?? "N/A");
    stat("30-day Pro volume", row.end_volume == null ? "N/A" : cash(row.end_volume));
    stat("Fee rate paid", row.turnover ? ((100 * row.fees) / row.turnover).toFixed(3) + "%" : "—");
    $("body").append(dl);
    $("body").append(node("h3", "Net return across models"));
    const scroll = node("div", undefined, "scroll");
    const table = node("table");
    const top = table.createTHead().insertRow();
    for (const text of ["Execution", "2022–24", "2025–Sep 2026"]) top.append(node("th", text));
    const tbody = table.createTBody();
    for (const name of modelNames) {
      const tr = tbody.insertRow();
      if (model === name) tr.setAttribute("aria-current", "true");
      tr.append(node("td", labels[name]));
      for (const window of ["development", "evaluation"]) {
        const alt = scenarios[window + name]?.[meta.index];
        const label = !alt ? "—" : alt.fills ? pct(alt.ret_pct) : "No fills";
        tr.append(node("td", label));
      }
    }
    scroll.append(table);
    $("body").append(
      scroll,
      node(
        "p",
        "Separate $2,500 accounts. Open inventory is marked at the final close. No forced exit.",
        "source",
      ),
    );
  }
  if (meta.url) {
    const line = node("p", meta.url, "source");
    try {
      const url = new URL(meta.url);
      if (
        url.protocol === "https:" &&
        !url.username &&
        !url.password &&
        !url.port &&
        ["github.com", "www.tradingview.com", "tradingview.com"].includes(url.hostname)
      ) {
        const link = node("a", url.href);
        link.href = url.href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        line.replaceChildren(link);
      }
    } catch {
      /* Non-URL source descriptions remain plain text. */
    }
    $("body").append(node("h3", "Source"), line);
  }
}

$("method").onclick = () => {
  openDialog("How to read this study", "Kraken · Historical paper trading");
  paragraph(
    "Scope",
    "This collection covers 920 community scripts with published ports, 210 author-distributed scripts and 127 local rules. It covers only a subset of TradingView. Coverage records unavailable and flagged sources. Community strategies supply long or flat direction. A rule derived from an indicator is a separate hypothesis. Port output may differ from the TradingView chart.",
  );
  paragraph(
    "Independent accounts",
    "Each market, rule, period and execution model starts with $2,500 in cash. The signal retains its earlier history. An existing long signal can therefore trigger a new entry in 2025. A daily close signal can first trade the following day. Positions are marked at the last close. No short selling or leverage.",
  );
  paragraph(
    "Indicator adaptations",
    "Community indicators use paired entry and exit events when available. Otherwise the first numeric line that varies over 20 consecutive closes is compared with its trailing mean. Different markets can select different lines. Open a row to see the exact rule.",
  );
  paragraph(
    "How signals were checked",
    "The community runs use published Python ports. The BTC check repeats the signal through December 2024 without later bars. A changed or unavailable prefix or a timing warning in the script removes it from the comparison. Some flags may apply only to drawing code. The check cannot detect every form of repainting.",
  );
  paragraph(
    "Comparisons",
    "Comparable accounts must pass the study screen, have at least five sell fills and have no risk flag. Fee reversal isolates accounts that turn a gain into a flat result or a loss after fees. Beat both requires a positive net return above buy and hold. Benchmark accounts are separate. Summaries count accounts, so a script tested on ten markets can count ten times. Searching many rules increases the chance of a lucky result.",
  );
  paragraph(
    "Limit orders at taker rates",
    "This extra run changes only the fee schedule on resting orders. It separates the value of lower rates from the effect of different prices and missed fills. The account size and tier can change as fees accumulate.",
  );
  paragraph(
    "No fee and net",
    "No fee repeats the simulation with commissions waived. Spreads, slippage and maker fill rules remain. Compounding changes future position sizes. Fee impact subtracts the net return from the no-fee return, in percentage points. Same fills before fees simply adds the paid fees back to the final equity. Net includes all modeled costs.",
  );
  paragraph(
    "Hold and risk",
    "Hold uses the same market, period and execution assumptions. The difference from hold is in percentage points (pp). Drawdown is the largest decline from a previous equity peak at daily closes, expressed as a positive loss magnitude.",
  );
  paragraph(
    "Pro fees",
    "Each fill uses the modeled Kraken Pro tier based on the prior 30 days of trading volume and eligible assets. The schedule is a December 2026 snapshot applied retrospectively. A new fill can change the rate on later fills. Kraken+ does not waive Pro fees. The app comparison assumes an existing subscription.",
  );
  for (const key of modelNames) paragraph(labels[key], explanations[key]);
  paragraph(
    "Execution uncertainty",
    "Maker orders that would cross at the open are rejected. Daily candles cannot establish queue priority or available volume at the quoted price. These historical periods have been examined before. They cannot establish future profitability.",
  );
};

$("results").onclick = () => switchView(false);
$("coverage").onclick = () => switchView(true);
$("query").oninput = refresh;
for (const id of ["kind", "coin", "window", "model", "basis", "status"]) $(id).onchange = refresh;
$("reset").onclick = () => {
  $("query").value = "";
  for (const id of ["kind", "coin", "window", "model", "basis"]) $(id).selectedIndex = 0;
  switchView(catalog);
};
$("sort").onchange = () => chooseSort($("sort").value);
$("direction").onclick = () => {
  descending = !descending;
  order();
};
function turn(delta) {
  offset += delta;
  page();
  document.querySelector(".ledger").scrollIntoView({ block: "start" });
}
$("prev").onclick = () => turn(-pageSize);
$("next").onclick = () => turn(pageSize);
async function unpack() {
  const encoded = $("data").textContent;
  $("data").remove();
  const bytes = Uint8Array.fromBase64
    ? Uint8Array.fromBase64(encoded)
    : Uint8Array.from(atob(encoded), (ch) => ch.charCodeAt(0));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  init(await new Response(stream).json());
}
unpack().catch(() => {
  $("study").hidden = true;
  $("loading").hidden = false;
  $("loading").textContent =
    "Could not read this study. Use a current version of Safari, Chrome or Firefox and a complete copy of the report.";
});
