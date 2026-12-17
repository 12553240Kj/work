// Фильтры и сортировка ниш. Чистые функции без DOM — их проверяют unit-тесты.
import { normalize } from './format.js';

export const SORTS = {
  score: { label: '↓ Оценка', fn: (a, b) => b.score - a.score },
  demand: { label: '↓ Спрос', fn: (a, b) => b.demand.buyer - a.demand.buyer },
  competition: { label: '↑ Конкуренция', fn: (a, b) => a.competition.index - b.competition.index },
  ticket: { label: '↓ Чек', fn: (a, b) => (b.ticket?.typ ?? -1) - (a.ticket?.typ ?? -1) },
  money: { label: '↓ Деньги в нише', fn: (a, b) => (b.money ?? -1) - (a.money ?? -1) },
  speed: { label: '↑ Срок до денег', fn: (a, b) => speedOf(a) - speedOf(b) || b.score - a.score },
};

function speedOf(n) {
  return n.plan?.first_money_days ?? 999;
}

export const TABS = ['diamond', 'check', 'all', 'method'];

export const DEFAULT_FILTERS = Object.freeze({
  tab: 'diamond', // одна из TABS
  query: '',
  spheres: [],
  minDemand: 0,
  maxCompetition: 100,
  minTicket: 0,
  noLicense: false,
  withPlan: false,
  showOther: false,
  sort: 'score',
});

export function searchText(n, sphereLabel = '') {
  const tails = (n.tails ?? []).map((t) => t[0]).join(' ');
  return normalize(`${n.name} ${n.query ?? ''} ${sphereLabel} ${tails}`);
}

export function matchesQuery(text, query) {
  const words = normalize(query).split(' ').filter(Boolean);
  return words.every((w) => text.includes(w));
}

export function matchesTab(n, tab, showOther) {
  if (tab === 'diamond') return n.cls === 'diamond';
  if (tab === 'check') return n.cls === 'check';
  return showOther || n.cls !== 'other';
}

export function applyFilters(niches, f, sphereLabels = {}) {
  const spheres = new Set(f.spheres);
  const out = niches.filter((n) => {
    if (!matchesTab(n, f.tab, f.showOther)) return false;
    if (spheres.size && !spheres.has(n.sphere)) return false;
    if (n.demand.buyer < f.minDemand) return false;
    if (n.competition.index > f.maxCompetition) return false;
    if (f.minTicket > 0 && (n.ticket?.typ ?? 0) < f.minTicket) return false;
    if (f.noLicense && n.plan?.license_required) return false;
    if (f.withPlan && !n.plan?.expert) return false;
    if (f.query) {
      n._search ??= searchText(n, sphereLabels[n.sphere]);
      if (!matchesQuery(n._search, f.query)) return false;
    }
    return true;
  });
  const sort = SORTS[f.sort] ?? SORTS.score;
  return out.sort((a, b) => sort.fn(a, b) || a.name.localeCompare(b.name, 'ru'));
}

export function countByClass(niches) {
  const counts = { diamond: 0, check: 0, watch: 0, crowded: 0, other: 0 };
  for (const n of niches) counts[n.cls] = (counts[n.cls] ?? 0) + 1;
  return counts;
}

// Ползунок спроса работает в логарифмической шкале: 0..100 → 0..maxValue.
export function sliderToDemand(pos, maxValue) {
  if (pos <= 0) return 0;
  const v = Math.round(10 ** ((pos / 100) * Math.log10(maxValue)));
  return roundNice(v);
}

export function demandToSlider(value, maxValue) {
  if (value <= 0) return 0;
  return Math.min(100, Math.round((Math.log10(value) / Math.log10(maxValue)) * 100));
}

export function roundNice(v) {
  if (v < 10) return v;
  const p = 10 ** (Math.floor(Math.log10(v)) - 1);
  return Math.round(v / p) * p;
}

// Состояние фильтров ↔ hash URL, чтобы ссылку на подборку можно было сохранить.
export function filtersToHash(f, openId) {
  const p = new URLSearchParams();
  for (const [k, def] of Object.entries(DEFAULT_FILTERS)) {
    const v = f[k];
    if (Array.isArray(def) ? v.length : v !== def) p.set(k, Array.isArray(v) ? v.join(',') : String(v));
  }
  if (openId) p.set('n', openId);
  return p.toString();
}

export function filtersFromHash(hash) {
  const p = new URLSearchParams(hash.replace(/^#/, ''));
  const f = { ...DEFAULT_FILTERS, spheres: [] };
  for (const [k, def] of Object.entries(DEFAULT_FILTERS)) {
    if (!p.has(k)) continue;
    const raw = p.get(k);
    if (Array.isArray(def)) f[k] = raw ? raw.split(',') : [];
    else if (typeof def === 'number') f[k] = Number.isFinite(Number(raw)) ? Number(raw) : def;
    else if (typeof def === 'boolean') f[k] = raw === 'true';
    else f[k] = raw;
  }
  if (!TABS.includes(f.tab)) f.tab = DEFAULT_FILTERS.tab;
  if (!(f.sort in SORTS)) f.sort = DEFAULT_FILTERS.sort;
  return { filters: f, openId: p.get('n') };
}
