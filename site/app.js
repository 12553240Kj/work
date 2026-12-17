// Точка входа сайта: вход по паролю, фильтры, список, карта ниш и карточка ниши.
import { NicheMap, sparkline } from './lib/charts.js';
import { decryptWithKey, decryptWithPassword, forgetKey, recallKey, rememberKey, WrongPassword } from './lib/crypto.js';
import { $, h } from './lib/dom.js';
import {
  applyFilters, countByClass, DEFAULT_FILTERS, demandToSlider, filtersFromHash, filtersToHash, SORTS,
  sliderToDemand,
} from './lib/filters.js';
import { compact, competitionLevel, num, pct, plural, rub, rubRange, rubShort } from './lib/format.js';

const PAGE = 40;
const CLASS_INFO = {
  diamond: { label: 'Бриллиант', icon: '💎' },
  check: { label: 'Тихий чек', icon: '💰' },
  watch: { label: 'На заметку', icon: '🔎' },
  crowded: { label: 'Конкурентно', icon: '⚔️' },
  other: { label: 'Не услуга / мало данных', icon: '·' },
};

const state = {
  report: null,
  envelope: null,
  filters: { ...DEFAULT_FILTERS, spheres: [] },
  view: 'list',
  shown: PAGE,
  openId: null,
  map: null,
};

// --- Вход ------------------------------------------------------------------------------------

async function loadEnvelope() {
  const res = await fetch('data.enc.json', { cache: 'no-store' });
  if (!res.ok) throw new Error(`Не удалось загрузить данные (${res.status})`);
  return res.json();
}

async function start() {
  applyTheme(localStorage.getItem('theme'));
  const form = $('#lock-form');
  form.addEventListener('submit', onUnlock);
  try {
    state.envelope = await loadEnvelope();
    const key = await recallKey(state.envelope);
    if (key) {
      try {
        showApp(await decryptWithKey(key, state.envelope));
        return;
      } catch {
        forgetKey();
      }
    }
  } catch (err) {
    setLockMessage(err.message);
  }
  $('#lock').hidden = false;
  $('#pw').focus();
}

async function onUnlock(e) {
  e.preventDefault();
  const pw = $('#pw').value;
  if (!pw) return;
  const btn = $('#unlock');
  btn.disabled = true;
  btn.textContent = 'Расшифровываю…';
  setLockMessage('');
  try {
    state.envelope ??= await loadEnvelope();
    const { key, data } = await decryptWithPassword(pw, state.envelope);
    if ($('#remember').checked) await rememberKey(key, state.envelope);
    $('#pw').value = '';
    showApp(data);
  } catch (err) {
    setLockMessage(err instanceof WrongPassword ? 'Неверный пароль. Попробуйте ещё раз.' : err.message);
    $('#lock-form').classList.remove('shake');
    void $('#lock-form').offsetWidth;
    $('#lock-form').classList.add('shake');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Открыть отчёт';
  }
}

function setLockMessage(text) {
  $('#lock-msg').textContent = text;
}

function lock() {
  forgetKey();
  location.hash = '';
  location.reload();
}

// --- Приложение ------------------------------------------------------------------------------

function showApp(report) {
  state.report = report;
  state.sphereLabels = Object.fromEntries(report.spheres.map((s) => [s.id, s.label]));
  state.byId = new Map(report.niches.map((n) => [n.id, n]));
  const parsed = filtersFromHash(location.hash);
  state.filters = parsed.filters;
  $('#lock').hidden = true;
  $('#app').hidden = false;
  renderStatic();
  bindControls();
  syncControls();
  render();
  if (parsed.openId && state.byId.has(parsed.openId)) openDetail(parsed.openId, false);
  window.addEventListener('hashchange', onHashChange);
}

function onHashChange() {
  const parsed = filtersFromHash(location.hash);
  const same = filtersToHash(parsed.filters) === filtersToHash(state.filters);
  if (!same) {
    state.filters = parsed.filters;
    syncControls();
    render();
  }
  if (parsed.openId && parsed.openId !== state.openId && state.byId.has(parsed.openId)) openDetail(parsed.openId, false);
  if (!parsed.openId && state.openId) closeDetail(false);
}

function pushHash() {
  const next = filtersToHash(state.filters, state.openId);
  if (location.hash.replace(/^#/, '') !== next) history.replaceState(null, '', next ? `#${next}` : location.pathname);
}

function renderStatic() {
  const { meta, niches } = state.report;
  const counts = countByClass(niches);
  $('#generated').textContent = meta.generated;
  const notice = $('#notice');
  notice.hidden = !meta.notice;
  notice.textContent = meta.notice ?? '';
  const kpis = [
    ['Фраз Wordstat разобрано', compact(meta.counts.phrases)],
    meta.counts.service_keys
      ? ['Вариантов услуг в хвостах запросов', compact(meta.counts.service_keys)]
      : ['Направлений в мозговом штурме', num(meta.counts.seeds)],
    ['Ниш проверено на конкуренцию', num(meta.counts.serp)],
    ['Бриллиантов', num(counts.diamond)],
    ['Тихий чек', num(counts.check)],
  ];
  $('#kpis').replaceChildren(...kpis.map(([label, value]) => h('div', { class: 'kpi' },
    h('span', { class: 'kpi-value' }, value), h('span', { class: 'kpi-label' }, label))));
  for (const btn of document.querySelectorAll('.tab')) {
    const tab = btn.dataset.tab;
    const n = tab === 'diamond' ? counts.diamond : tab === 'check' ? counts.check : tab === 'all'
      ? niches.length - counts.other : null;
    btn.querySelector('.tab-count').textContent = n === null ? '' : num(n);
  }
  $('#sort').replaceChildren(...Object.entries(SORTS).map(([k, s]) => h('option', { value: k }, s.label)));
  const chips = state.report.spheres
    .map((s) => ({ ...s, n: niches.filter((x) => x.sphere === s.id && x.cls !== 'other').length }))
    .filter((s) => s.n > 0);
  $('#sphere-chips').replaceChildren(...chips.map((s) => h('button', {
    class: 'chip', type: 'button', dataset: { sphere: s.id }, 'aria-pressed': 'false',
  }, `${s.icon ?? ''} ${s.label}`.trim(), h('span', { class: 'chip-n' }, num(s.n)))));
  renderMethod();
  state.maxDemand = Math.max(...niches.map((n) => n.demand.buyer), 1000);
}

function bindControls() {
  for (const btn of document.querySelectorAll('.tab')) {
    btn.addEventListener('click', () => setFilter({ tab: btn.dataset.tab }));
  }
  let t;
  $('#q').addEventListener('input', (e) => {
    clearTimeout(t);
    t = setTimeout(() => setFilter({ query: e.target.value }), 150);
  });
  $('#sort').addEventListener('change', (e) => setFilter({ sort: e.target.value }));
  $('#sphere-chips').addEventListener('click', (e) => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    const set = new Set(state.filters.spheres);
    if (set.has(chip.dataset.sphere)) set.delete(chip.dataset.sphere);
    else set.add(chip.dataset.sphere);
    setFilter({ spheres: [...set] });
  });
  $('#filters-btn').addEventListener('click', () => {
    const panel = $('#filters-panel');
    panel.hidden = !panel.hidden;
    $('#filters-btn').setAttribute('aria-expanded', String(!panel.hidden));
  });
  $('#f-demand').addEventListener('input', (e) => setFilter({ minDemand: sliderToDemand(Number(e.target.value), state.maxDemand) }));
  $('#f-comp').addEventListener('input', (e) => setFilter({ maxCompetition: Number(e.target.value) }));
  $('#f-ticket').addEventListener('input', (e) => setFilter({ minTicket: ticketSteps[Number(e.target.value)] }));
  $('#f-license').addEventListener('change', (e) => setFilter({ noLicense: e.target.checked }));
  $('#f-plan').addEventListener('change', (e) => setFilter({ withPlan: e.target.checked }));
  $('#f-other').addEventListener('change', (e) => setFilter({ showOther: e.target.checked }));
  $('#f-reset').addEventListener('click', () => setFilter({ ...DEFAULT_FILTERS, spheres: [], tab: state.filters.tab }));
  for (const btn of document.querySelectorAll('#view button')) {
    btn.addEventListener('click', () => {
      state.view = btn.dataset.view;
      render();
    });
  }
  $('#more').addEventListener('click', () => {
    state.shown += PAGE;
    renderList(state.current);
  });
  $('#list').addEventListener('click', (e) => {
    const card = e.target.closest('.card');
    if (card) openDetail(card.dataset.id);
  });
  $('#list').addEventListener('keydown', (e) => {
    const card = e.target.closest('.card');
    if (card && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      openDetail(card.dataset.id);
    }
  });
  $('#quick').addEventListener('click', (e) => {
    const card = e.target.closest('[data-id]');
    if (card) openDetail(card.dataset.id);
  });
  $('#theme').addEventListener('click', toggleTheme);
  $('#lock-btn').addEventListener('click', lock);
  $('#sheet').addEventListener('click', (e) => {
    if (e.target.matches('.sheet-backdrop, .sheet-close, .sheet-close *')) closeDetail();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && state.openId) closeDetail();
  });
}

const ticketSteps = [0, 1000, 3000, 5000, 10000, 20000, 50000, 100000, 300000];

function setFilter(patch) {
  state.filters = { ...state.filters, ...patch };
  state.shown = PAGE;
  syncControls();
  render();
}

function syncControls() {
  const f = state.filters;
  for (const btn of document.querySelectorAll('.tab')) {
    btn.setAttribute('aria-selected', String(btn.dataset.tab === f.tab));
  }
  if ($('#q').value !== f.query) $('#q').value = f.query;
  $('#sort').value = f.sort;
  for (const chip of document.querySelectorAll('#sphere-chips .chip')) {
    chip.setAttribute('aria-pressed', String(f.spheres.includes(chip.dataset.sphere)));
  }
  $('#f-demand').value = demandToSlider(f.minDemand, state.maxDemand ?? 1000);
  $('#f-demand-v').textContent = f.minDemand ? `от ${num(f.minDemand)}` : 'любой';
  $('#f-comp').value = f.maxCompetition;
  $('#f-comp-v').textContent = f.maxCompetition >= 100 ? 'любая' : `до ${f.maxCompetition}`;
  const ti = Math.max(0, ticketSteps.findIndex((v) => v >= f.minTicket));
  $('#f-ticket').value = ti;
  $('#f-ticket-v').textContent = f.minTicket ? `от ${rub(f.minTicket)}` : 'любой';
  $('#f-license').checked = f.noLicense;
  $('#f-plan').checked = f.withPlan;
  $('#f-other').checked = f.showOther;
  const active = [f.minDemand > 0, f.maxCompetition < 100, f.minTicket > 0, f.noLicense, f.withPlan, f.showOther,
    f.spheres.length > 0].filter(Boolean).length;
  $('#filters-count').textContent = active ? String(active) : '';
  for (const btn of document.querySelectorAll('#view button')) {
    btn.setAttribute('aria-pressed', String(btn.dataset.view === state.view));
  }
}

function render() {
  const f = state.filters;
  const isMethod = f.tab === 'method';
  $('#browse').hidden = isMethod;
  $('#method').hidden = !isMethod;
  pushHash();
  if (isMethod) return;
  const list = applyFilters(state.report.niches, f, state.sphereLabels);
  state.current = list;
  updateSphereCounts(f);
  const total = list.length;
  $('#result-line').textContent = `${num(total)} ${plural(total, ['ниша', 'ниши', 'ниш'])}`
    + (f.tab === 'all' ? '' : ` · ${CLASS_INFO[f.tab].label.toLowerCase()}`);
  renderQuick(f.tab === 'diamond' && !f.query && !f.spheres.length);
  const showMap = state.view === 'map';
  $('#map').hidden = !showMap;
  if (showMap) {
    state.map ??= new NicheMap($('#map'), {
      onOpen: (id) => openDetail(id),
      zone: state.report.meta.thresholds,
    });
    const context = state.report.niches.filter((n) => n.cls !== 'other');
    state.map.setData(context, list);
  }
  renderList(list);
}

// Счётчики на чипах сфер показывают, сколько ниш останется при текущих фильтрах (без учёта самих сфер).
function updateSphereCounts(f) {
  const counts = {};
  for (const n of applyFilters(state.report.niches, { ...f, spheres: [] }, state.sphereLabels)) {
    counts[n.sphere] = (counts[n.sphere] ?? 0) + 1;
  }
  for (const chip of document.querySelectorAll('#sphere-chips .chip')) {
    const n = counts[chip.dataset.sphere] ?? 0;
    chip.querySelector('.chip-n').textContent = num(n);
    chip.classList.toggle('chip-empty', n === 0);
  }
}

function renderQuick(visible) {
  const box = $('#quick');
  const picks = (state.report.quick ?? []).map((id) => state.byId.get(id)).filter(Boolean);
  box.hidden = !visible || !picks.length;
  if (box.hidden) return;
  $('#quick-row').replaceChildren(...picks.map((n) => h('button', { class: 'quick-card', type: 'button', dataset: { id: n.id } },
    h('span', { class: 'quick-days' }, n.plan?.first_money_days ? `первые деньги ≈ ${n.plan.first_money_days} дн.` : ''),
    h('strong', {}, n.name),
    h('span', { class: 'quick-meta' }, `${num(n.demand.buyer)} запросов/мес · чек ≈ ${rubShort(n.ticket?.typ)}`))));
}

function renderList(list) {
  const slice = list.slice(0, state.shown);
  $('#list').replaceChildren(...slice.map(card));
  if (!list.length) {
    $('#list').append(h('p', { class: 'empty' }, 'Ничего не нашлось. Ослабьте фильтры или очистите поиск.'));
  }
  $('#more').hidden = list.length <= state.shown;
  $('#more').textContent = `Показать ещё (${num(list.length - state.shown)})`;
}

function badge(cls) {
  const info = CLASS_INFO[cls];
  return h('span', { class: `badge b-${cls}` }, `${info.icon} ${info.label}`);
}

function compBar(index) {
  return h('span', { class: 'comp', style: `--v:${index}` }, h('span', { class: 'comp-fill' }));
}

function card(n) {
  return h('article', { class: 'card', dataset: { id: n.id }, tabindex: '0', role: 'button', 'aria-label': n.name },
    h('div', { class: 'card-top' }, badge(n.cls), h('span', { class: 'sphere' }, state.sphereLabels[n.sphere])),
    h('h3', {}, n.name),
    h('div', { class: 'metrics' },
      metric('Спрос в месяц', num(n.demand.buyer), n.demand.trend != null ? trendTag(n.demand.trend) : null),
      metric('Конкуренция', `${Math.round(n.competition.index)}`, h('span', { class: 'muted' }, competitionLevel(n.competition.index)), compBar(n.competition.index)),
      metric('Средний чек', n.ticket?.typ ? `≈ ${rubShort(n.ticket.typ)}` : '—')),
    n.why ? h('p', { class: 'why' }, n.why) : null);
}

function metric(label, value, ...extra) {
  return h('div', { class: 'metric' }, h('span', { class: 'm-label' }, label), h('span', { class: 'm-value' }, value), ...extra);
}

function trendTag(trend) {
  const cls = trend > 0.05 ? 'up' : trend < -0.05 ? 'down' : 'flat';
  const arrow = cls === 'up' ? '↗' : cls === 'down' ? '↘' : '→';
  return h('span', { class: `trend ${cls}`, title: 'Изменение спроса за год' }, `${arrow} ${pct(trend)}`);
}

// --- Карточка ниши ---------------------------------------------------------------------------

function openDetail(id, push = true) {
  const n = state.byId.get(id);
  if (!n) return;
  state.returnFocus = document.activeElement;
  state.openId = id;
  $('#detail').replaceChildren(...detail(n));
  const sheet = $('#sheet');
  sheet.hidden = false;
  document.body.classList.add('no-scroll');
  sheet.querySelector('.sheet-body').scrollTop = 0;
  sheet.querySelector('.sheet-close').focus({ preventScroll: true });
  if (n.demand.months?.length) sparkline($('#spark'), n.demand.months, state.report.meta.period_start);
  if (push) pushHash();
}

function closeDetail(push = true) {
  state.openId = null;
  $('#sheet').hidden = true;
  document.body.classList.remove('no-scroll');
  if (state.returnFocus?.isConnected) state.returnFocus.focus({ preventScroll: true });
  if (push) pushHash();
}

function section(title, ...body) {
  return h('section', { class: 'd-sec' }, h('h3', {}, title), ...body);
}

function detail(n) {
  const c = n.competition;
  const d = n.demand;
  const out = [];
  out.push(h('header', { class: 'd-head' },
    h('div', { class: 'card-top' }, badge(n.cls), h('span', { class: 'sphere' }, state.sphereLabels[n.sphere])),
    h('h2', { id: 'detail-title' }, n.name),
    n.why ? h('p', { class: 'why big' }, n.why) : null));
  out.push(h('div', { class: 'd-kpis' },
    tile('Спрос заказчиков в месяц', num(d.buyer), `всего запросов ${num(d.total)}`),
    tile('Конкуренция', `${Math.round(c.index)} из 100`, competitionLevel(c.index)),
    tile('Средний чек', n.ticket ? rub(n.ticket.typ) : '—', n.ticket ? rubRange(n.ticket.min, n.ticket.max) : 'нет цен в выдаче'),
    tile('Деньги в нише в месяц', n.money ? rubShort(n.money) : '—', state.report.meta.money_note ?? 'спрос × чек × конверсия')));

  if (n.plan) out.push(planSection(n.plan));

  out.push(section('Спрос',
    d.months?.length ? h('div', { class: 'spark-box', id: 'spark' }) : h('p', { class: 'muted' }, 'Помесячной динамики нет: ниша проверялась по срезу Wordstat.'),
    h('ul', { class: 'facts' },
      d.trend != null ? h('li', {}, 'За год: ', trendTag(d.trend)) : null,
      d.peak ? h('li', {}, `Пик сезона: ${d.peak}`) : null,
      h('li', {}, `Доля коммерческих запросов: ${Math.round((d.buyer_share ?? 0) * 100)}%`)),
    n.tails?.length ? tailsList(n.tails) : null));

  out.push(section('Конкуренция в выдаче Яндекса (Москва)',
    c.samples > 1 ? h('p', { class: 'muted' }, `Замеров выдачи: ${c.samples}. Показан самый конкурентный из них: реклама и конкуренты — по максимуму.`) : null,
    h('div', { class: 'comp-grid' },
      stat(`${c.ads}`, 'реклам в спецразмещении'),
      stat(`${c.relevant ?? '—'}`, 'страниц под эту услугу в топ-10'),
      stat(`${c.main_pages ?? '—'}`, 'профильных сайтов (главные страницы)'),
      stat(c.supply ? num(c.supply) : '—', 'исполнителей на агрегаторах'),
      stat(`${c.providers}`, 'сайтов исполнителей в топ-10'),
      stat(`${c.aggregators}`, 'агрегаторов в топ-10')),
    c.articles ? h('p', { class: 'muted' }, `Ещё ${c.articles} ${plural(c.articles, ['статья', 'статьи', 'статей'])} в топ-10: их не считаем конкурентами.`) : null,
    c.ad_domains?.length ? h('p', { class: 'muted' }, 'Рекламируются: ', c.ad_domains.join(', ')) : h('p', { class: 'muted' }, 'Рекламы по запросу нет.'),
    c.top_domains?.length ? h('p', { class: 'muted' }, 'В топе: ', c.top_domains.join(', ')) : null));

  if (n.ticket?.samples?.length) {
    out.push(section('Цены, найденные в выдаче', h('p', { class: 'muted' }, n.ticket.samples.map(rub).join(' · '))));
  }
  const q = encodeURIComponent(n.query ?? n.name);
  out.push(h('p', { class: 'd-links' },
    h('a', { href: `https://yandex.ru/search/?text=${q}&lr=213`, target: '_blank', rel: 'noopener noreferrer' }, 'Открыть выдачу Яндекса'),
    h('a', { href: `https://wordstat.yandex.ru/?region=213&view=table&words=${q}`, target: '_blank', rel: 'noopener noreferrer' }, 'Открыть Wordstat')));
  return out;
}

function planSection(p) {
  return section('Как запустить',
    p.model ? h('p', { class: 'muted plan-model' }, `Модель: ${p.model}${p.expert ? '' : ' (типовой план для сферы)'}`) : null,
    h('div', { class: 'plan-grid' },
      p.hire ? planItem('Кого нанять', p.hire) : null,
      p.license ? planItem('Лицензии и допуски', p.license) : null,
      p.start_cost ? planItem('Стартовые вложения', rubRange(p.start_cost[0], p.start_cost[1])) : null,
      p.revenue_month ? planItem('Выручка одного исполнителя', `${rubRange(p.revenue_month[0], p.revenue_month[1])} в месяц`) : null,
      p.first_money_days ? planItem('Первые деньги', `через ${p.first_money_days} ${plural(p.first_money_days, ['день', 'дня', 'дней'])}`) : null),
    p.channels?.length ? h('div', {}, h('h4', {}, 'Где брать клиентов'), h('ol', { class: 'steps' }, p.channels.map((x) => h('li', {}, x)))) : null,
    p.steps?.length ? h('div', {}, h('h4', {}, 'Первая неделя'), h('ol', { class: 'steps' }, p.steps.map((x) => h('li', {}, x)))) : null,
    p.risks ? h('p', { class: 'risk' }, h('strong', {}, 'Риски: '), p.risks) : null);
}

function planItem(label, value) {
  return h('div', { class: 'plan-item' }, h('span', { class: 'm-label' }, label), h('span', {}, value));
}

function tile(label, value, sub) {
  return h('div', { class: 'tile' }, h('span', { class: 'm-label' }, label), h('span', { class: 'tile-value' }, value),
    h('span', { class: 'muted' }, sub));
}

function stat(value, label) {
  return h('div', { class: 'stat' }, h('strong', {}, value), h('span', {}, label));
}

function tailsList(tails) {
  const max = Math.max(...tails.map((t) => t[1]), 1);
  return h('div', {}, h('h4', {}, 'Что ищут'), h('ul', { class: 'tails' }, tails.map(([text, v]) => h('li', {},
    h('span', { class: 't-text' }, text), h('span', { class: 't-val' }, num(v)),
    h('span', { class: 't-bar', style: `--w:${(v / max) * 100}%` })))));
}

// --- Методика --------------------------------------------------------------------------------

function renderMethod() {
  const blocks = state.report.meta.method ?? [];
  $('#method').replaceChildren(h('h2', {}, 'Как считали'), ...blocks.map((b) => h('section', { class: 'd-sec' },
    h('h3', {}, b.h), ...(b.p ?? []).map((t) => h('p', {}, t)), b.list ? h('ul', { class: 'facts' }, b.list.map((t) => h('li', {}, t))) : null)));
}

// --- Тема ------------------------------------------------------------------------------------

function applyTheme(theme) {
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
}

function toggleTheme() {
  const current = document.documentElement.dataset.theme
    ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  const next = current === 'dark' ? 'light' : 'dark';
  localStorage.setItem('theme', next);
  applyTheme(next);
  state.map?.draw();
}

start();
