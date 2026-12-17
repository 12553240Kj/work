// Форматирование чисел и слов для интерфейса. Чистые функции, покрыты тестами (tests/js).

const nf = new Intl.NumberFormat('ru-RU');

export function num(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return '—';
  return nf.format(Math.round(n));
}

// 1 234 → «1,2 тыс.», 2 500 000 → «2,5 млн». Ниже 10 000 — полное число.
export function compact(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return '—';
  const abs = Math.abs(n);
  const one = (v) => v.toFixed(v < 10 ? 1 : 0).replace('.', ',').replace(/,0$/, '');
  if (abs >= 1e9) return `${one(n / 1e9)} млрд`;
  if (abs >= 1e6) return `${one(n / 1e6)} млн`;
  if (abs >= 1e4) return `${one(n / 1e3)} тыс.`;
  return num(n);
}

export function rub(n) {
  return n === null || n === undefined ? '—' : `${num(n)} ₽`;
}

export function rubRange(min, max) {
  if (min == null && max == null) return '—';
  if (min == null || max == null || min === max) return rub(min ?? max);
  return `${compactRub(min)}–${compactRub(max)}`;
}

export function rubShort(n) {
  return n === null || n === undefined ? '—' : compactRub(n);
}

function compactRub(n) {
  if (n >= 1e6) return `${(n / 1e6).toFixed(1).replace('.', ',').replace(/,0$/, '')} млн ₽`;
  if (n >= 1e4) return `${num(n / 1e3)} тыс. ₽`;
  return rub(n);
}

// plural(5, ['ниша', 'ниши', 'ниш']) → «ниш»
export function plural(n, forms) {
  const a = Math.abs(n) % 100;
  const b = a % 10;
  if (a > 10 && a < 20) return forms[2];
  if (b > 1 && b < 5) return forms[1];
  if (b === 1) return forms[0];
  return forms[2];
}

export function pct(x, digits = 0) {
  if (x === null || x === undefined || Number.isNaN(x)) return '—';
  const v = (x * 100).toFixed(digits).replace('.', ',');
  return `${x > 0 ? '+' : ''}${v}%`;
}

// Уровень конкуренции словами — пороги совпадают с методикой отчёта.
export function competitionLevel(index) {
  if (index == null) return 'нет данных';
  if (index < 35) return 'низкая';
  if (index < 55) return 'умеренная';
  if (index < 75) return 'высокая';
  return 'перегрето';
}

export function normalize(text) {
  return String(text ?? '').toLowerCase().replace(/ё/g, 'е').replace(/\s+/g, ' ').trim();
}
