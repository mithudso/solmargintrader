import { strongSignal } from './scalp-auto.js';

export function paperFilter(call, forecasts, slopes) {
  const direction = strongSignal(call);
  if (!direction) return 'Waiting for a strong 30s call';
  if (![5, 15].every(h => forecasts[h] === direction)) return '5s and 15s must agree with 30s';
  if (slopes.find(row => row.window === 5 && row.ready)?.slopeVote !== (direction === 'up' ? 1 : -1)) return '5s slope does not confirm';
  return '';
}
