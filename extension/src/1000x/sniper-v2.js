/** Closed-bar market context only. No bridge to order entry or Auto. */
import { calendarRisk } from './sniper-calendar.js';

const panel = new Set(['BTC', 'ETH', 'SOL', 'LTC', 'LINK']);
const riskOff = ['Panic', 'Strong downtrend', 'Distribution'];
const regimes = [...riskOff, 'Strong uptrend', 'Weak uptrend', 'Compression', 'Expansion', 'Sideways', 'Uncertain'];
const percent = n => (n > 0 ? '+' : '') + n.toFixed(2) + '%';

export function validV2(scan, asset, step, now) {
  const v = scan?.v2, m = v?.metrics;
  if (!v || v.version !== 2 || !asset || v.asset !== asset || scan.asset !== asset ||
      scan.version !== 1 || scan.source !== 'Coinbase spot' || v.step !== step || scan.step !== step ||
      ![300, 3600, 86400].includes(step) || !Number.isSafeInteger(v.as_of) || v.as_of <= 0 ||
      v.as_of !== scan.as_of || v.as_of % step || scan.expires_at !== v.as_of + step ||
      !Number.isFinite(now) || now < v.as_of * 1000 || now >= scan.expires_at * 1000 ||
      v.day !== Math.floor(v.as_of / 86400) * 86400 || ![-1, 0, 1].includes(v.btc) ||
      typeof v.reason !== 'string' || !v.reason || !regimes.includes(v.regime) ||
      ![v.trend, v.switch, v.breakout, v.pulse].every(b => typeof b === 'boolean') ||
      (v.breakout && step !== 3600) || !m || ![m.rsi, m.atr, m.volume, m.volatility, m.gap, m.stress, m.price].every(Number.isFinite) ||
      m.rsi < 0 || m.rsi > 100 || m.price <= 0 || m.volatility <= 0 || m.volume <= 0 || m.atr < 0 ||
      (v.btc === -1 && m.gap >= 0) || (v.btc === 1 && m.gap <= 0) || (step === 86400 && !v.pulse) ||
      !Array.isArray(v.leaders) || v.leaders.length !== panel.size) return false;
  const seen = new Set();
  for (const [i, coin] of v.leaders.entries()) {
    if (!panel.has(coin?.asset) || seen.has(coin.asset) || typeof coin.above !== 'boolean' ||
        ![coin.day, coin.week, coin.month].every(Number.isFinite) ||
        (i && coin.week > v.leaders[i - 1].week)) return false;
    seen.add(coin.asset);
  }
  if (v.leaders.filter(c => c.above).length !== v.breadth) return false;
  const long = v.btc === 1 && v.breadth >= 3 && !riskOff.includes(v.regime) &&
    (v.trend || v.switch || v.breakout) && v.pulse;
  return long ? v.status === 'long' && m.gap > 0 && Number.isFinite(v.weight) && v.weight > 0 && v.weight <= 1 &&
    Math.abs(v.weight - Math.min(1, 30 / m.volatility)) < 1e-9 : v.status === 'cash' && v.weight === 0;
}

function cell(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

export function renderV2(root, scan, asset, step, now) {
  const ok = validV2(scan, asset, step, now);
  for (const add of root.querySelectorAll('button')) add.disabled = !ok;
  const body = root.querySelector('.market-body');
  body.replaceChildren();
  root.dataset.state = ok ? scan.v2.status : 'unavailable';
  if (!ok) {
    body.append(cell('p', scan ? 'Waiting for complete daily BTC, ETH, SOL, LTC and LINK data and a current interval.' :
      'No current market reading. New entries are blocked.'));
    return;
  }
  const v = scan.v2, m = v.metrics;
  const state = v.status === 'long' ? 'Long · ' + (100 * v.weight).toFixed(0) + '% spot allocation' : 'Cash';
  body.append(cell('strong', state), cell('p', v.reason), cell('p', 'BTC 200 control · ' + (m.gap > 0 ? 'Long' : 'Cash')));
  const calendar = step < 86400 && calendarRisk(asset, v.as_of * 1000);
  if (calendar) {
    const entry = !v.weight ? 'Cash' : !calendar.stake ? 'New entries paused'
      : (100 * v.weight * calendar.stake).toFixed(1) + '% of budget for a new entry';
    body.append(cell('p', 'Calendar paper preview · ' + calendar.time + ' · ' + entry));
  }
  const list = cell('dl', '');
  for (const [key, value] of [
    ['BTC trend', ['Bear', 'Mixed', 'Bull'][v.btc + 1]],
    ['BTC vs SMA 200', percent(m.gap)], ['7 flat closes¹', percent(m.stress)],
    ['Breadth', v.breadth + ' / 5'], [asset + ' daily', v.regime],
    ['Annual volatility', m.volatility.toFixed(1) + '%'],
    ['RSI 14', m.rsi.toFixed(1)], ['ATR 14', m.atr.toFixed(2) + '%'], ['Volume', m.volume.toFixed(2) + '×'],
  ]) {
    const box = cell('div', '');
    box.append(cell('dt', key), cell('dd', value));
    list.append(box);
  }
  const active = [v.trend && 'Trend', v.switch && 'Regime', v.breakout && 'Breakout'].filter(Boolean);
  body.append(list, cell('p', 'Active rules · ' + (active.join(' + ') || 'None')));
  const table = cell('table', '');
  table.append(cell('caption', 'Leaders by 7-day return · ' + new Date(v.day * 1000).toISOString().slice(0, 10) + ' UTC'));
  const heading = table.createTHead().insertRow();
  for (const key of ['Coin', '1D', '7D', '30D', '> SMA 50']) heading.append(cell('th', key));
  const rows = table.createTBody();
  for (const coin of v.leaders) {
    const row = rows.insertRow();
    row.append(cell('th', coin.asset));
    for (const x of [coin.day, coin.week, coin.month]) {
      const value = row.insertCell();
      value.textContent = percent(x);
      value.dataset.sign = Math.sign(x);
    }
    row.insertCell().textContent = coin.above ? 'Yes' : 'No';
  }
  body.append(table);
}
