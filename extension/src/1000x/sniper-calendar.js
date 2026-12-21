/**
 * Fixed Coinbase USD sample, 2023-01-01 through 2026-12-18. Mean absolute
 * hourly open-to-close returns in percent on complete New York weekdays.
 * The reference excludes 10–11 ET. See the Sniper guide for transfer limits.
 */
const profiles = {
  SOL: { reference: 0.6261, morning: [0.8475, 1.0022, 0.8354],
    months: { 6: 'June weaker', 7: 'July stronger', 9: 'September stronger' } },
  BTC: { reference: 0.3391, morning: [0.5518, 0.6594, 0.4873],
    months: { 2: 'February stronger', 10: 'October stronger' } },
  ETH: { reference: 0.4319, morning: [0.6494, 0.7798, 0.6054],
    months: { 6: 'June weaker' } },
};

const eastern = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', weekday: 'short', day: 'numeric',
  hourCycle: 'h23', hour: '2-digit', minute: '2-digit',
});

// atMs is the receipt of the decision, never the later fill or exit.
// Directional observations are deliberately separate from stake sizing.
export function calendarRisk(symbol, atMs) {
  if (typeof symbol !== 'string' || !Object.hasOwn(profiles, symbol) ||
      !Number.isSafeInteger(atMs) || atMs <= 0 || atMs > 8640000000000000) return null;
  const date = new Date(atMs);
  const { weekday, day, hour, minute } = Object.fromEntries(
    eastern.formatToParts(date).map(part => [part.type, part.value]));
  const { reference, morning, months } = profiles[symbol];
  const workday = weekday !== 'Sat' && weekday !== 'Sun';
  const move = workday ? morning[Number(hour) - 9] ?? null : null;
  const stake = weekday === 'Sat' ? 0 : move === null ? 1 : Math.min(1, reference / move);
  const notes = [];
  if (weekday === 'Wed') notes.push('Wednesday stronger');
  if (weekday === 'Thu') notes.push('Thursday weaker');
  if (workday && symbol === 'SOL' && hour === '11') notes.push('SOL 11 am weaker');
  if (Number(day) === 13) notes.push('13th stronger');
  const month = months[date.getUTCMonth() + 1];
  if (month) notes.push(month + ' (UTC)');
  return { stake, move, reference, time: weekday + ' ' + hour + ':' + minute + ' ET', notes };
}
