// View state is local to one table. Never change the monitor's snapshots or ranking.
const tables = {
  market: {
    columns: { market: 'Market', price: 'Price', signal: 'Signal', tests: 'Tests', net: 'Best net' },
    extra: { venue: 'Venue', approved: 'Approved', status: 'Status', leader: 'Best strategy' },
    initial: '',
  },
  test: {
    columns: { id: 'Strategy', net: 'Backtest', trades: 'Trades', side: 'Side', active: 'Active' },
    extra: { paper_trades: 'Paper trades', paper_net: 'Paper net', open_net: 'Open net', entry: 'Entry', exit: 'Exit' },
    initial: 'net',
  },
  opportunity: {
    columns: { market: 'Coin', phase: 'Status', id: 'Strategy', side: 'Side', score: 'Score %', winRate: 'Wins %', trades: 'Trades', net: 'Net USD' },
    extra: { venue: 'Venue', entry: 'Entry', exit: 'Exit', reason: 'Reason' },
    initial: '',
  },
  log: { columns: { at: 'Time UTC', kind: 'Event', message: 'Message' }, initial: 'at' },
};
const numeric = new Set(['score', 'winRate', 'price', 'tests', 'approved', 'net', 'trades', 'paper_trades', 'paper_net', 'open_net']);
const defaultDesc = key => numeric.has(key) || key === 'at';
const collator = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });
export const stamp = s => Number.isSafeInteger(s) && s > 0 && s <= 8_640_000_000_000
  ? new Date(s * 1000).toISOString().slice(0, 19).replace('T', ' ') : '—';

function value(row, key) {
  const raw = row[key];
  if ((key === 'paper_trades' || key === 'paper_net') && !Object.hasOwn(row, key)) return 0;
  if (defaultDesc(key)) return Number.isFinite(raw) ? raw : null;
  if (key === 'active' && typeof raw === 'boolean') return raw ? 'yes' : 'no';
  return typeof raw === 'string' && raw ? raw : null;
}

const compare = {
  '=': (a, b) => a === b, '!=': (a, b) => a !== b,
  '>': (a, b) => a > b, '>=': (a, b) => a >= b, '<': (a, b) => a < b, '<=': (a, b) => a <= b,
};

// Compile once per edit. An incomplete numeric comparison cannot silently include rows.
export function columnFilter(key, term) {
  const text = term.trim().toLowerCase();
  if (!text) return () => true;
  if (numeric.has(key)) {
    const match = /^(!=|<=|>=|=|<|>)?\s*([+-]?(?:\d+\.?\d*|\.\d+))$/.exec(text);
    if (!match || !Number.isFinite(Number(match[2]))) return null;
    const test = compare[match[1] || '='], target = Number(match[2]);
    return row => {
      const number = value(row, key);
      return number !== null && test(number, target);
    };
  }
  return row => {
    const field = value(row, key);
    if (field === null) return key === 'signal' && text === 'none';
    return (key === 'at' ? stamp(field) : field.toLowerCase()).includes(text);
  };
}

export function columnRows(source, key, descending, filters = []) {
  const rows = source.filter(row => filters.every(test => test && test(row)));
  if (!key) return rows;
  return rows.sort((a, b) => {
    const left = value(a, key), right = value(b, key);
    if (left === null || right === null) return Number(left === null) - Number(right === null);
    let order;
    if (key === 'market') {
      order = collator.compare(a.symbol || left.split(':').at(-1), b.symbol || right.split(':').at(-1))
        || collator.compare(left, right);
    } else order = defaultDesc(key) ? left - right : collator.compare(left, right);
    return descending ? -order : order;
  });
}

function element(tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
}

// Mount once outside the polling loop. Inputs retain their value, caret and focus.
export function columnView(name, redraw) {
  const root = document.getElementById(name + '-table'), scroll = root.querySelector('.scroll');
  const { columns, extra, initial } = tables[name];
  const fields = { ...columns, ...extra };
  const title = root.querySelector('table').getAttribute('aria-label');
  const head = root.querySelector('thead').insertRow();
  const toolbar = element('div'), order = element('select'), direction = element('button');
  const toggle = element('button'), reset = element('button', 'Reset'), count = element('span');
  const panel = element('div'), help = element('p'), error = element('p');
  const filters = new Map();
  let sort = initial, descending = defaultDesc(initial);

  toolbar.className = 'row column-tools';
  order.setAttribute('aria-label', title + ' sort column');
  if (!initial) order.add(new Option('Default order', ''));
  toggle.id = name + '-filters';
  panel.id = name + '-fields';
  panel.className = 'column-fields';
  panel.hidden = true;
  toggle.setAttribute('aria-controls', panel.id);
  toggle.setAttribute('aria-expanded', 'false');
  toggle.addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute('aria-expanded', String(!panel.hidden));
  });
  reset.id = name + '-reset';
  reset.title = 'Restore ' + title.toLowerCase() + ' order and clear column filters. Keep search and venue.';
  reset.addEventListener('click', () => {
    for (const input of panel.querySelectorAll('input')) {
      input.value = '';
      input.removeAttribute('aria-invalid');
    }
    filters.clear();
    choose(initial, false);
  });
  help.id = name + '-help';
  help.textContent = name === 'log' ? 'Match text or part of a UTC date and time.'
    : 'Match text or compare numbers with =, !=, <, <=, > or >=. All filters must match.';
  error.setAttribute('role', 'alert');
  panel.append(help);
  toolbar.append(element('span', 'Sort'), order, direction, toggle, reset);
  if (name !== 'market') toolbar.append(count);
  root.prepend(toolbar, panel, error);

  for (const [key, label] of Object.entries(fields)) {
    order.add(new Option(label, key));
    if (Object.hasOwn(columns, key)) {
      const th = element('th'), button = element('button', label);
      th.scope = 'col';
      button.dataset.sort = key;
      button.addEventListener('click', () => choose(key));
      th.append(button);
      head.append(th);
    }
    const field = element('label', label), input = element('input');
    input.type = 'search';
    input.dataset.filter = key;
    input.placeholder = numeric.has(key) ? 'e.g. >=0' : key === 'signal' ? 'long, short, none'
      : key === 'active' ? 'yes or no' : key === 'at' ? 'YYYY-MM-DD' : 'Contains';
    input.setAttribute('aria-describedby', help.id);
    input.addEventListener('input', () => {
      const test = columnFilter(key, input.value);
      if (input.value.trim()) filters.set(key, test);
      else filters.delete(key);
      input.setAttribute('aria-invalid', String(!test));
      update();
    });
    field.append(input);
    panel.append(field);
  }

  function choose(key, reverse = true) {
    descending = reverse && key === sort ? !descending : defaultDesc(key);
    sort = key;
    update();
  }
  function update(render = true) {
    const current = descending ? 'descending' : 'ascending';
    order.value = sort;
    direction.disabled = !sort;
    direction.textContent = sort ? descending ? '↓' : '↑' : '↕';
    direction.setAttribute('aria-label', sort ? fields[sort] + ' ' + current + '. Reverse order' : 'Choose a sort column');
    toggle.textContent = filters.size ? 'Filters · ' + filters.size : 'Filters';
    toggle.dataset.active = String(filters.size > 0);
    const invalid = [...filters].filter(([, test]) => !test).map(([key]) => fields[key]);
    error.textContent = invalid.length ? 'Enter a number or comparison such as >=10 for ' + invalid.join(', ') + '.' : '';
    for (const th of head.cells) {
      if (th.firstChild.dataset.sort === sort) th.setAttribute('aria-sort', current);
      else th.removeAttribute('aria-sort');
    }
    if (render) {
      scroll.scrollTop = 0;
      redraw();
    }
  }
  order.addEventListener('change', () => choose(order.value));
  direction.addEventListener('click', () => choose(sort));
  update(false);
  return {
    apply(rows, total = rows.length) {
      const visible = columnRows(rows, sort, descending, [...filters.values()]);
      count.textContent = visible.length + ' of ' + total;
      return visible;
    },
    top() { scroll.scrollTop = 0; },
  };
}
