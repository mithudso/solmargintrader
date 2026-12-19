// Read only the adjacent, atomically replaced paper snapshot. No exchange access.
"use strict";
const $ = (selector) => document.querySelector(selector);
const all = (selector) => Array.from(document.querySelectorAll(selector));
const esc = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const icon = (name) => '<svg class="icon" aria-hidden="true"><use href="#' + name + '"/></svg>';
const labels = { walk: "Forward walk", grid: "Grid study" };
const money = (n, digits = 2) =>
  n == null
    ? "—"
    : Math.abs(n).toLocaleString("en-US", {
        style: "currency",
        currency: "USD",
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });
const signed = (n, digits = 2) => (n == null ? "—" : (n > 0 ? "+" : n < 0 ? "−" : "") + money(n, digits));
const precision = (n) => (n !== 0 && Math.abs(n) < 0.01 ? 4 : 2);
const pnl = (n) => signed(n, precision(n));
const side = (n) => (n > 0 ? "gain" : n < 0 ? "loss" : "");
const fmt = (n) => (n == null ? "—" : n.toLocaleString("en-US"));
const pct = (n) => (n == null ? "—" : Number(n.toFixed(n !== 0 && Math.abs(n) < 0.01 ? 4 : 2)) + "%");
const utc = (t, opt) => new Date(t * 1000).toLocaleString("en-GB", { timeZone: "UTC", ...opt });
const date = (t) => (t ? utc(t, { month: "short", day: "numeric" }) : "—");
const hour = (t) => (t ? utc(t, { hour: "2-digit", minute: "2-digit" }) : "—");
const stamp = (t) => (t ? date(t) + " · " + hour(t) + " UTC" : "—");
const seconds = () => Math.floor(Date.now() / 1000);
function since(t) {
  if (!t) return "No data";
  const s = seconds() - t;
  if (s < -5) return "Clock mismatch";
  return s < 60
    ? Math.max(0, s) + "s ago"
    : s < 3600
      ? Math.floor(s / 60) + "m ago"
      : s < 86400
        ? Math.floor(s / 3600) + "h ago"
        : Math.floor(s / 86400) + "d ago";
}
const prefs = {
  scope: "all",
  source: "walk",
  plot: "range",
  sort: "net",
  order: -1,
  query: "",
  model: "",
  filter: "",
  descriptions: true,
  auto: true,
  dark: matchMedia("(prefers-color-scheme: dark)").matches,
  ...history.state,
};
function remember() {
  history.replaceState(prefs, "");
}
function pressed(selector, value) {
  for (const button of all("[data-" + selector + "]"))
    button.setAttribute("aria-pressed", String(button.dataset[selector] === value));
}
function theme() {
  document.documentElement.dataset.theme = prefs.dark ? "dark" : "light";
  $("#theme").innerHTML = icon(prefs.dark ? "sun" : "moon");
}
let data,
  accounts = [],
  selected = null,
  version = 0,
  problem = "",
  loading = false;
const studies = Object.keys(labels);
const clean = (state) => ["ok", "complete", "waiting"].includes(state);
// Avoid announcing unchanged live regions every time the clock ticks.
function announce(selector, text) {
  const el = $(selector);
  if (el.textContent !== text) el.textContent = text;
}
function condition(s) {
  if (s.state === "complete") return ["complete", "Finished"];
  if (s.state === "error" || s.state === "unavailable")
    return [s.state, s.state === "error" ? "Paused" : "Unavailable"];
  if (s.service.state !== "ok") return ["error", s.service.label];
  if (s.state === "stale" || (s.updated && s.stale_after && seconds() - s.updated > s.stale_after))
    return ["stale", "Stale data"];
  if (s.state === "warning") return ["warning", "Check data"];
  if (s.state === "waiting") return ["waiting", "Waiting"];
  return ["ok", s.service.label];
}
function status() {
  const now = seconds();
  $("#utc").textContent =
    utc(now, { day: "numeric", month: "short", year: "numeric" }) +
    "  ·  " +
    utc(now, { hour: "2-digit", minute: "2-digit", second: "2-digit" }) +
    " UTC";
  let warning = problem;
  if (data) {
    $("#snapshotAge").textContent = "Updated " + since(data.generated);
    if (!warning && (now - data.generated > 90 || data.generated - now > 5))
      warning = prefs.auto
        ? "Snapshot out of date. Showing the last saved values. Check the monitor job."
        : "Auto refresh is off. Refresh to see current results.";
    let issues = 0,
      online = 0;
    for (const name of studies) {
      const s = data[name],
        card = $("#" + name + "Card"),
        [state, label] = condition(s);
      const badge = card.querySelector(".health");
      badge.textContent = label;
      badge.dataset.level = state;
      const info = card.querySelector(".study-info");
      info.textContent =
        state === "stale" ? "No recent updates. Showing the last recorded values." : s.message;
      info.hidden = clean(state) || (s.service.state !== "ok" && s.state === "ok");
      card.querySelector("time").textContent = since(s.updated);
      if (!clean(state)) issues++;
      if (state === "ok") online++;
    }
    const headline = warning
      ? "Refresh needed"
      : issues
        ? issues + (issues === 1 ? " study needs attention" : " studies need attention")
        : online === 2
          ? "2 studies online"
          : online + " of 2 collecting";
    announce("#health", headline);
    $("#health").dataset.level = warning || issues ? "warning" : "ok";
    if ($("#detail").open && selected) {
      const row = accounts.find((r) => r.id === selected);
      if (row && $("#detailWarning")) {
        const [state, label] = condition(data[row.study]);
        const notice = [warning, clean(state) ? "" : label, row.warning].filter(Boolean).join(" · ");
        announce("#detailWarning", notice);
        $("#detailWarning").hidden = !notice;
      }
    }
  } else if (warning) {
    announce("#health", "No snapshot");
    $("#health").dataset.level = "error";
  }
  announce("#alert", warning);
  $("#alert").hidden = !warning;
}
function metric(label, value, extra = "") {
  return "<div><dt>" + label + '</dt><dd class="' + extra + '">' + value + "</dd></div>";
}
function study(name) {
  const s = data[name],
    walk = name === "walk",
    rows = s.rows;
  const n = rows.length,
    filled = rows.filter((r) => r.fills).length;
  const values = n ? fmt(n) : "—",
    fills = n ? fmt(rows.reduce((a, b) => a + b.fills, 0)) : "—";
  const next =
    s.end && s.through >= s.end
      ? "Ended " + date(s.end)
      : s.next
        ? (walk ? "Decision " : "Close ") + hour(s.next) + " UTC"
        : "";
  const title = walk
    ? "Public trades and order books · 45 second polls"
    : "Completed hourly candles · 15 minute polls";
  const link = walk ? "../kraken-forward/index.html" : "../kraken-grid-paper/index.html";
  const last = walk
    ? metric("Past gaps", n ? fmt(s.gaps) : "—")
    : metric("Hours", s.hours == null ? "—" : fmt(s.hours) + "<small> / " + fmt(s.required) + "</small>");
  const timing = walk
    ? fmt(s.observations) +
      " observations · " +
      fmt(s.decisions) +
      " decisions · " +
      fmt(s.skipped) +
      " skipped"
    : fmt(s.gaps) + " missing coin-hours · Ends " + stamp(s.end);
  const card = $("#" + name + "Card");
  const expanded = card.querySelector("details")?.open;
  const focused = card.contains(document.activeElement) ? document.activeElement.tagName : null;
  card.innerHTML =
    '<div class="row card-head"><h2><a href="' +
    link +
    '" target="_blank" rel="noopener" title="Open ' +
    labels[name] +
    ' report"><span class="studyicon ' +
    name +
    '">' +
    icon(name) +
    "</span>" +
    labels[name] +
    icon("external") +
    '</a></h2><span class="health"></span></div>' +
    '<p class="study-info" hidden></p><dl class="strip">' +
    metric("Accounts", values) +
    metric("Traded", n ? fmt(filled) : "—") +
    metric("Fills", fills) +
    last +
    "</dl>" +
    '<div class="row tail"><span title="' +
    title +
    '">Last poll <time title="' +
    stamp(s.updated) +
    '"></time></span><span title="' +
    stamp(s.next) +
    '">' +
    next +
    "</span></div>" +
    "<details" +
    (expanded ? " open" : "") +
    "><summary>Collection details</summary><div>" +
    title +
    "<br>Started " +
    stamp(s.start) +
    "<br>Observed through " +
    stamp(s.through) +
    "<br>" +
    timing +
    "</div></details>";
  if (focused) card.querySelector(focused)?.focus({ preventScroll: true });
}
function ranges(s) {
  // Only aggregate synchronized measurements. High and low may change accounts.
  if (!s.rows.length) return [];
  const points = s.rows[0].history;
  return points.flatMap(([time], i) => {
    if (!s.rows.every((r) => r.history[i]?.[0] === time)) return [];
    const net = s.rows.map((r) => r.history[i][1]).sort((a, b) => a - b);
    const mid = Math.floor(net.length / 2);
    return [[time, net.at(-1), (net[mid] + net[Math.floor((net.length - 1) / 2)]) / 2, net[0]]];
  });
}
function spacing(value) {
  const p = 10 ** Math.floor(Math.log10(value));
  return [1, 2, 2.5, 5, 10].find((step) => step * p >= value) * p;
}
// SVG axes and points are calculated only from recorded samples.
function graphic(target, points, series, bars, readout) {
  const parent = $(target);
  if (!points.length) {
    parent.removeAttribute("tabindex");
    parent.removeAttribute("aria-label");
    parent.onkeydown = parent.onpointerleave = parent.onblur = parent.onpointermove = null;
    parent.innerHTML = '<p class="blank">Waiting for observations</p>';
    return;
  }
  const width = Math.max(210, parent.clientWidth),
    height = parent.clientHeight;
  const numbers = points.flatMap((p) => p.slice(1));
  const high = Math.max(0, ...numbers),
    low = Math.min(0, ...numbers);
  const step = bars ? Math.max(1, spacing(high / 4 || 1)) : spacing((high - low) / 4 || 0.5);
  const bottom = Math.floor(low / step),
    top = Math.ceil(high / step) || (bottom < 0 ? 0 : 1);
  const digits = step < 1 ? Math.min(4, Math.ceil(-Math.log10(step)) + 1) : step % 1 ? 1 : 0;
  const tick = (n) => (bars ? fmt(n) : signed(n, digits).replace("+", ""));
  const left = Math.max(tick(bottom * step).length, tick(top * step).length) * 7 + 11;
  const right = width - 14,
    base = height - 27;
  const y = (n) => base - ((base - 12) * (n / step - bottom)) / (top - bottom);
  const span = points.at(-1)[0] - points[0][0];
  const slot = (right - left) / points.length;
  const x = (i) =>
    !span
      ? (right + left) / 2
      : bars
        ? left + slot * (i + 0.5)
        : left + ((right - left) * (points[i][0] - points[0][0])) / span;
  const out = [];
  for (let i = bottom; i <= top; i++) {
    const yy = y(i * step);
    out.push(
      '<line x1="' +
        left +
        '" x2="' +
        right +
        '" y1="' +
        yy +
        '" y2="' +
        yy +
        '" class="rule ' +
        (i === 0 ? "zero" : "") +
        '"/><text x="' +
        (left - 10) +
        '" y="' +
        (yy + 4) +
        '" text-anchor="end">' +
        tick(i * step) +
        "</text>",
    );
  }
  const count = Math.max(2, Math.min(points.length, Math.floor((right - left) / 76)));
  let prior = -100;
  points.forEach(([t], i) => {
    if (i && i < points.length - 1 && (x(i) - prior < (right - left) / (count + 0.5) || right - x(i) < 64))
      return;
    const anchor = points.length === 1 ? "middle" : !i ? "start" : i === points.length - 1 ? "end" : "middle";
    out.push(
      '<text x="' +
        x(i) +
        '" y="' +
        (height - 4) +
        '" text-anchor="' +
        anchor +
        '">' +
        (span >= 86400 * 2 ? date(t) : hour(t)) +
        "</text>",
    );
    prior = x(i);
  });
  if (bars) {
    const bw = Math.min(44, slot * 0.68);
    points.forEach((p, i) =>
      out.push(
        '<rect x="' +
          (x(i) - bw / 2) +
          '" y="' +
          y(p[1]) +
          '" width="' +
          bw +
          '" height="' +
          Math.max(0, y(0) - y(p[1])) +
          '" rx="3" fill="var(--accent)"/>',
      ),
    );
  } else {
    series.forEach((color, j) => {
      const path = points.map((p, i) => (i ? "L" : "M") + x(i) + "," + y(p[j + 1])).join(" ");
      if (j !== 1 && points.length > 1)
        out.push(
          '<path d="' +
            path +
            " L" +
            x(points.length - 1) +
            "," +
            y(0) +
            " H" +
            left +
            ' Z" opacity=".08" fill="var(--' +
            color +
            ')"/>',
        );
      out.push(
        '<path d="' +
          path +
          '" fill="none" stroke="var(--' +
          color +
          ')" stroke-linejoin="round" stroke-width="2.3"/>',
      );
      const r = points.length < 13 ? 3.4 : 2;
      points.forEach((p, i) =>
        out.push(
          '<circle cx="' +
            x(i) +
            '" cy="' +
            y(p[j + 1]) +
            '" r="' +
            r +
            '" stroke="var(--panel)" stroke-width="1" fill="var(--' +
            color +
            ')"/>',
        ),
      );
    });
  }
  const desc = readout(points.at(-1));
  parent.innerHTML =
    '<svg role="img" aria-label="' +
    esc(desc) +
    '" width="100%" height="100%">' +
    out.join("") +
    '<line class="guide" y1="8" y2="' +
    base +
    '" visibility="hidden"/></svg><output hidden></output>';
  const el = parent.querySelector("output"),
    line = parent.querySelector(".guide");
  let active = points.length - 1;
  const show = (i) => {
    active = i;
    line.setAttribute("visibility", "visible");
    for (const attr of ["x1", "x2"]) line.setAttribute(attr, x(i));
    el.textContent = readout(points[i]);
    el.hidden = false;
    el.style.left = Math.max(0, Math.min(width - el.offsetWidth, x(i) - el.offsetWidth / 2)) + "px";
  };
  const hide = () => {
    el.hidden = true;
    line.setAttribute("visibility", "hidden");
  };
  parent.tabIndex = 0;
  parent.setAttribute("aria-label", "Explore samples with left and right arrows");
  parent.onpointermove = (e) => {
    const offset = e.clientX - parent.getBoundingClientRect().left;
    let closest = 0;
    for (let i = 1; i < points.length; i++)
      if (Math.abs(x(i) - offset) < Math.abs(x(closest) - offset)) closest = i;
    show(closest);
  };
  parent.onpointerleave = parent.onblur = hide;
  parent.onkeydown = (e) => {
    if (e.key === "Escape") hide();
    if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    show(Math.max(0, Math.min(points.length - 1, active + (e.key === "ArrowRight" ? 1 : -1))));
  };
}
function chart() {
  const s = data[prefs.source],
    bars = prefs.plot === "activity",
    walk = prefs.source === "walk";
  const points = bars ? s.activity : ranges(s),
    last = points.at(-1);
  $("#graphTitle").textContent = bars ? "Hourly fills" : "Net P&L range";
  let caption = walk ? "Exit value after costs" : "Marked account value";
  let legend = "";
  if (bars) {
    const total = points.reduce((n, p) => n + p[1], 0);
    legend =
      metric("Fills shown", fmt(total)) +
      metric("Hour bins", fmt(points.length)) +
      metric("Peak per hour", points.length ? fmt(Math.max(...points.map((p) => p[1]))) : "—");
    caption =
      "All accounts · Up to 24 UTC hours" + (walk ? " · Includes partial hours" : " · Closed hours only");
  } else if (last) {
    legend =
      metric("Highest", pnl(last[1]), "gain") +
      metric("Median", pnl(last[2]), "accent") +
      metric("Lowest", pnl(last[3]), "loss");
    caption +=
      " · " +
      (walk ? "Decision samples and latest" : "Daily marks and latest") +
      " · " +
      date(points[0][0]) +
      (date(last[0]) !== date(points[0][0]) ? " – " + date(last[0]) : "");
  }
  $("#legend").innerHTML = "<dl>" + legend + "</dl>";
  if (points.length === 1 && !bars) caption += " · One sample";
  $("#caption").textContent = points.length ? caption : s.message;
  graphic(
    "#chart",
    points,
    ["gain", "accent", "loss"],
    bars,
    (p) =>
      stamp(p[0]) +
      (bars
        ? " · " + fmt(p[1]) + " fills"
        : "\nHigh " + pnl(p[1]) + " · Median " + pnl(p[2]) + " · Low " + pnl(p[3])),
  );
}
const modes = {
  pro: "Pro",
  strict: "Strict",
  app: "Kraken+",
  cash: "Cash",
  base: "Base",
  stress: "Stress",
  none: "Cash",
};
const filters = {
  "": () => true,
  filled: (r) => r.fills > 0,
  empty: (r) => !r.fills,
  positive: (r) => r.net > 0,
  negative: (r) => r.net < 0,
  warning: (r) => r.warning || !clean(condition(data[r.study])[0]),
};
const columns = {
  id: "Strategy",
  mode: "Model",
  nav: "Value",
  net: "Net P&L",
  trend: "History",
  dd: "Max DD",
  fees: "Fees",
  fills: "Fills",
  tier: "Tier",
};
const amount = (r) =>
  r.family === "cash" ? "—" : r.tier == null ? "—" : r.tier + (r.study === "grid" ? " peak" : "");
function spark(r) {
  const a = r.history;
  if (a.length < 2) return "—";
  const values = a.map((p) => p[1]);
  const lo = Math.min(0, ...values),
    hi = Math.max(0, ...values);
  const x = (t) => 1 + (84 * (t - a[0][0])) / (a.at(-1)[0] - a[0][0] || 1);
  const y = (v) => (!hi && !lo ? 13 : 24 - (22 * (v - lo)) / (hi - lo));
  const line = a.map(([t, v]) => x(t).toFixed(1) + "," + y(v).toFixed(1)).join(" ");
  return (
    '<svg aria-hidden="true" width="86" height="26" class="spark ' +
    side(r.net) +
    '"><line class="rule" x1="0" x2="86" y1="' +
    y(0) +
    '" y2="' +
    y(0) +
    '"/><polyline fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" points="' +
    line +
    '"/></svg>'
  );
}
function tableRow(r) {
  const model = esc(modes[r.mode] || r.mode);
  const secondary =
    r.study === "walk"
      ? r.coin || ""
      : r.gap && r.target
        ? pct(r.gap / 100) + " gap · " + pct(r.target / 100) + " sell"
        : "";
  const note = r.warning ? '<span class="warning" title="' + esc(r.warning) + '">Check account</span>' : "";
  const name = r.guide?.title || r.id;
  const meta =
    (r.study === "grid" ? "Grid · " + model : esc(r.id)) + (secondary ? " · " + esc(secondary) : "");
  const brief = r.guide ? '<span class="brief">' + esc(r.guide.summary) + "</span>" : "";
  return (
    '<tr data-id="' +
    esc(r.id) +
    '" data-study="' +
    r.study +
    '">' +
    '<td><button class="account" aria-haspopup="dialog"><span class="studyicon ' +
    r.study +
    '">' +
    icon(r.study) +
    '</span><span><strong title="' +
    esc(r.id) +
    '">' +
    esc(name) +
    "</strong><small>" +
    meta +
    "</small>" +
    brief +
    note +
    "</span></button></td>" +
    '<td><span class="tag">' +
    model +
    "</span></td><td>" +
    money(r.nav) +
    '</td><td data-net="' +
    r.net +
    '" class="' +
    side(r.net) +
    '">' +
    pnl(r.net) +
    "</td><td>" +
    spark(r) +
    "</td>" +
    "<td>" +
    pct(r.dd) +
    "</td><td>" +
    money(r.fees, precision(r.fees)) +
    "</td><td>" +
    fmt(r.fills) +
    "</td><td>" +
    amount(r) +
    "</td><td>" +
    icon("arrow") +
    "</td></tr>"
  );
}
function tableHead() {
  const cols = Object.entries(columns);
  $("#columns").innerHTML =
    cols
      .map(([key, text]) =>
        key === "trend"
          ? "<th>History</th>"
          : '<th><button data-sort="' + key + '">' + text + icon("sort") + "</button></th>",
      )
      .join("") + "<th></th>";
  $("#sortMobile").innerHTML = cols
    .flatMap(([key, text]) =>
      key === "trend"
        ? []
        : [-1, 1].map(
            (order) =>
              '<option value="' + key + "," + order + '">' + text + (order === 1 ? " ↑" : " ↓") + "</option>",
          ),
    )
    .join("");
}
function table() {
  const query = prefs.query.trim().toLowerCase().split(/\s+/);
  const list = accounts.filter(
    (r) =>
      (prefs.scope === "all" || prefs.scope === r.study) &&
      (!prefs.model || r.mode === prefs.model) &&
      filters[prefs.filter](r) &&
      query.every((q) => r.keywords.includes(q)),
  );
  const k = prefs.sort === "id" ? "strategy" : prefs.sort;
  list.sort((a, b) => {
    if (a[k] == null && b[k] != null) return 1;
    if (b[k] == null && a[k] != null) return -1;
    const diff = typeof a[k] === "string" ? a[k].localeCompare(b[k]) : a[k] - b[k];
    return prefs.order * diff || a.id.localeCompare(b.id);
  });
  for (const button of all("[data-sort]")) {
    const th = button.parentNode;
    if (button.dataset.sort === prefs.sort)
      th.setAttribute("aria-sort", prefs.order === 1 ? "ascending" : "descending");
    else th.removeAttribute("aria-sort");
  }
  $("#sortMobile").value = prefs.sort + "," + prefs.order;
  const focus = document.activeElement.closest("#rows tr")?.dataset.id;
  const body = $("#rows");
  body.innerHTML = list.map(tableRow).join("");
  body.dataset.version = String(++version);
  if (focus) focusRow(focus);
  const traded = list.filter((r) => r.fills > 0).length;
  const gain = list.filter((r) => r.net > 0).length;
  const loss = list.filter((r) => r.net < 0).length;
  $("#count").innerHTML =
    fmt(list.length) +
    " of " +
    fmt(accounts.length) +
    " accounts · " +
    fmt(traded) +
    ' traded · <b class="gain">' +
    fmt(gain) +
    ' positive</b> · <b class="loss">' +
    fmt(loss) +
    " negative</b>";
  $("#reset").hidden = !(prefs.model || prefs.query || prefs.filter);
  $("#empty").hidden = !!list.length;
  $("#empty").textContent = !accounts.length
    ? "No account data available. Check the study status."
    : "No accounts match these filters.";
  pressed("scope", prefs.scope);
}
function focusRow(id) {
  const row = all("#rows tr").find((el) => el.dataset.id === id);
  (row?.querySelector("button") || $("#query")).focus({ preventScroll: true });
}
function descriptions() {
  $("#accounts").classList.toggle("expanded", prefs.descriptions);
  $("#descriptions").setAttribute("aria-pressed", String(prefs.descriptions));
  $("#descriptions").textContent = prefs.descriptions ? "Hide descriptions" : "Show descriptions";
}
function strategy(r, s) {
  const guide = r.guide;
  $("#strategyName").textContent = guide?.title || "Strategy unavailable";
  $("#detailTitle").textContent = r.id;
  $("#detailMeta").textContent = " · " + labels[r.study] + " · " + (modes[r.mode] || r.mode);
  $("#summary").textContent = guide?.summary || "No verified rules for this account.";
  $("#position").textContent = r.position || "Position unavailable.";
  $("#asOf").textContent = stamp(s.through || s.updated);
  const sections = [
    ["selection", "Asset selection"],
    ["entry", "Entry and sizing"],
    ["exit", "Exit and rebalancing"],
    ["cadence", "Decision timing"],
    ["execution", "Simulated execution"],
    ["test", r.rule === "grid" ? "Pass criteria" : "Why this test"],
  ];
  $("#guide").innerHTML = guide
    ? "<dl>" +
      sections
        .map(([key, label]) => "<div><dt>" + label + "</dt><dd>" + esc(guide[key]) + "</dd></div>")
        .join("") +
      "</dl>"
    : "";
}
function detail() {
  const r = accounts.find((r) => r.id === selected);
  if (!r) {
    $("#detail").close();
    return;
  }
  const s = data[r.study],
    walk = r.study === "walk";
  const detail = $("#detail");
  if (!detail.open) {
    detail.dataset.view = "rules";
    pressed("pane", "rules");
  }
  strategy(r, s);
  const breakdown = walk
    ? metric("Resting orders", fmt(r.open)) +
      metric("Maker rate", r.maker_bp == null ? "—" : pct(r.maker_bp / 100)) +
      metric("Taker rate", r.taker_bp == null ? "—" : pct(r.taker_bp / 100))
    : metric("Cycles", fmt(r.cycles)) +
      metric("Bid gap", r.gap ? pct(r.gap / 100) : "—") +
      metric("Sell markup", r.target ? pct(r.target / 100) : "—");
  const historyDeltas = walk
    ? metric("1d change", pnl(r.delta_1d)) +
      metric("7d change", pnl(r.delta_7d)) +
      metric("30d change", pnl(r.delta_30d))
    : "";
  const timing = walk
    ? "Walk value estimates sale proceeds after costs. History includes recent decisions and the latest observation."
    : "Grid value includes inventory at the last close. History uses daily marks and the latest partial day.";
  $("#inspector").innerHTML =
    "<h3>Paper performance</h3>" +
    '<dl class="detail-grid">' +
    metric("Net P&L", pnl(r.net), side(r.net)) +
    metric("Return", pct(r.net / 25), side(r.net)) +
    metric("Max drawdown", pct(r.dd)) +
    "</dl>" +
    '<div id="line"></div><dl class="detail-grid">' +
    metric(walk ? "Exit value" : "Marked value", money(r.nav)) +
    metric("Cash", money(r.cash)) +
    metric("Paid fees", money(r.fees, precision(r.fees))) +
    metric("Fills", fmt(r.fills)) +
    metric("Maker fills", fmt(r.maker)) +
    metric("Taker fills", fmt(r.taker)) +
    metric(walk ? "Current tier" : "Peak tier", r.family === "cash" ? "—" : fmt(r.tier)) +
    metric("30d volume", money(r.volume)) +
    metric("Start balance", "$2,500") +
    breakdown +
    historyDeltas +
    '</dl><p class="muted">' +
    timing +
    " Partial executions count as fills.</p>";
  if (!detail.open) {
    detail.showModal();
    detail.scrollTop = 0;
  }
  status();
  if ($("#line").clientWidth)
    graphic("#line", r.history, [side(r.net) || "accent"], false, (p) => stamp(p[0]) + " · " + pnl(p[1]));
}
function render() {
  accounts = [];
  for (const name of studies) {
    study(name);
    for (const row of data[name].rows) {
      const mode = row.model || row.profile;
      const keywords = [
        row.id,
        row.coin,
        row.family,
        mode,
        modes[mode],
        labels[name],
        ...Object.values(row.guide || {}),
      ]
        .join(" ")
        .toLowerCase();
      accounts.push({ ...row, study: name, mode, keywords, strategy: row.guide?.title || row.id });
    }
  }
  for (const button of all("[data-scope]")) {
    const name = button.dataset.scope;
    button.querySelector("span").textContent = name === "all" ? accounts.length : data[name].rows.length;
  }
  status();
  chart();
  table();
  if (selected) detail();
}
function bind() {
  tableHead();
  theme();
  descriptions();
  $("#descriptions").onclick = () => {
    prefs.descriptions = !prefs.descriptions;
    descriptions();
    remember();
  };
  for (const button of all("[data-pane]"))
    button.onclick = () => {
      $("#detail").dataset.view = button.dataset.pane;
      pressed("pane", button.dataset.pane);
      detail();
      $("#detail").scrollTop = 0;
    };
  $("#theme").onclick = () => {
    prefs.dark = !prefs.dark;
    theme();
    remember();
  };
  $("#auto").setAttribute("aria-pressed", String(prefs.auto));
  $("#auto").onclick = () => {
    prefs.auto = !prefs.auto;
    $("#auto").setAttribute("aria-pressed", String(prefs.auto));
    remember();
    if (prefs.auto) refresh();
  };
  $("#reload").onclick = refresh;
  $("#model").innerHTML =
    '<option value="">All models</option>' +
    Object.entries(modes)
      .map(
        ([v, text]) =>
          '<option value="' +
          v +
          '">' +
          text +
          (v === "none" ? " · grid" : v === "cash" ? " · walk" : "") +
          "</option>",
      )
      .join("");
  for (const name of ["model", "filter", "query", "source"]) {
    const el = $("#" + name);
    el.value = prefs[name];
    el.oninput = () => {
      prefs[name] = el.value;
      remember();
      if (data) name === "source" ? chart() : table();
    };
  }
  for (const b of all("[data-scope]"))
    b.onclick = () => {
      prefs.scope = b.dataset.scope;
      prefs.model = "";
      $("#model").value = "";
      if (prefs.scope !== "all") prefs.source = prefs.scope;
      $("#source").value = prefs.source;
      remember();
      if (data) {
        chart();
        table();
      }
    };
  for (const b of all("[data-plot]"))
    b.onclick = () => {
      prefs.plot = b.dataset.plot;
      pressed("plot", prefs.plot);
      remember();
      if (data) chart();
    };
  pressed("plot", prefs.plot);
  $("#reset").onclick = () => {
    for (const k of ["query", "model", "filter"]) prefs[k] = $("#" + k).value = "";
    table();
    remember();
    $("#query").focus();
  };
  for (const b of all("[data-sort]"))
    b.onclick = () => {
      const sort = b.dataset.sort;
      prefs.order = sort === prefs.sort ? -prefs.order : ["id", "mode"].includes(sort) ? 1 : -1;
      prefs.sort = sort;
      table();
      remember();
    };
  $("#sortMobile").onchange = (e) => {
    const [k, d] = e.target.value.split(",");
    prefs.sort = k;
    prefs.order = Number(d);
    table();
    remember();
  };
  $("#rows").onclick = (e) => {
    const tr = e.target.closest("tr");
    if (!tr || (!e.target.closest("button") && getSelection()?.toString())) return;
    selected = tr.dataset.id;
    detail();
  };
  $("#close").onclick = () => $("#detail").close();
  $("#detail").onclose = () => {
    focusRow(selected);
    selected = null;
  };
  $("#detail").onclick = (e) => {
    if (e.target === $("#detail") && e.clientX !== 0) {
      const rect = e.target.getBoundingClientRect();
      if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom)
        e.target.close();
    }
  };
  let resize;
  window.onresize = () => {
    clearTimeout(resize);
    resize = setTimeout(() => {
      if (data) chart();
      if (selected) detail();
    }, 100);
  };
}
function refresh() {
  if (loading) return;
  loading = $("#reload").disabled = true;
  const tag = document.createElement("script");
  let received = false;
  window.krakenSnapshot = (next) => {
    if (next.generated < (data?.generated || 0)) return;
    data = next;
    problem = "";
    render();
    received = true;
  };
  tag.onload = tag.onerror = () => {
    loading = $("#reload").disabled = false;
    tag.remove();
    delete window.krakenSnapshot;
    if (!received) {
      problem =
        "Snapshot unavailable. " +
        (data ? "Showing the last saved values. " : "") +
        "Check the local monitor job.";
      status();
    }
  };
  tag.src = "snapshot.js?t=" + Date.now();
  document.head.append(tag);
}
bind();
status();
refresh();
setInterval(status, 1000);
setInterval(() => {
  if (prefs.auto && !document.hidden) refresh();
}, 30000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && prefs.auto) refresh();
});
