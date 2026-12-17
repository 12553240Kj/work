// Графики: карта ниш (canvas, тысячи точек) и линия спроса по месяцам (SVG).
// Цвета берутся из CSS-переменных, поэтому светлая и тёмная темы переключаются без перерисовки логики.
import { compact, num, rubRange } from './format.js';

const CLASS_VAR = { diamond: '--series-1', check: '--series-2', watch: '--series-3' };
const MONTHS = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];

function cssVar(el, name) {
  return getComputedStyle(el).getPropertyValue(name).trim();
}

export function niceLogTicks(max) {
  const ticks = [];
  for (let v = 10; v <= max * 1.0001; v *= 10) ticks.push(v);
  return ticks;
}

// --- Карта ниш -------------------------------------------------------------------------------

export class NicheMap {
  constructor(root, { onOpen, zone }) {
    this.root = root;
    this.onOpen = onOpen;
    this.zone = zone; // { minDemand, maxCompetition } — зона бриллиантов
    this.canvas = root.querySelector('canvas');
    this.tip = root.querySelector('.map-tip');
    this.context = [];
    this.points = [];
    this.hover = null;
    this.pad = { l: 40, r: 12, t: 12, b: 34 };
    this.canvas.addEventListener('pointermove', (e) => this.#onMove(e));
    this.canvas.addEventListener('pointerleave', () => this.#setHover(null));
    this.canvas.addEventListener('click', (e) => this.#onClick(e));
    new ResizeObserver(() => this.draw()).observe(this.canvas);
  }

  setData(context, highlighted) {
    this.context = context;
    this.points = highlighted;
    this.maxDemand = Math.max(1000, ...context.map((n) => n.demand.buyer));
    this.draw();
  }

  #x(demand, w) {
    const lo = 1;
    const hi = Math.log10(this.maxDemand);
    const v = Math.log10(Math.max(demand, 10));
    return this.pad.l + ((v - lo) / (hi - lo)) * (w - this.pad.l - this.pad.r);
  }

  #y(index, h) {
    return this.pad.t + (1 - index / 100) * (h - this.pad.t - this.pad.b);
  }

  draw() {
    const { canvas } = this;
    const rect = canvas.getBoundingClientRect();
    if (!rect.width) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const w = rect.width;
    const h = rect.height;
    ctx.clearRect(0, 0, w, h);
    const grid = cssVar(this.root, '--grid');
    const axis = cssVar(this.root, '--axis');
    const ink2 = cssVar(this.root, '--ink-2');
    const surface = cssVar(this.root, '--surface');

    // Зона бриллиантов: справа (спрос выше порога) и снизу (конкуренция ниже порога).
    const zx = this.#x(this.zone.minDemand, w);
    const zy = this.#y(this.zone.maxCompetition, h);
    ctx.fillStyle = cssVar(this.root, '--zone');
    ctx.fillRect(zx, zy, w - this.pad.r - zx, this.#y(0, h) - zy);
    ctx.fillStyle = ink2;
    ctx.font = '12px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.textAlign = 'right';
    ctx.fillText('зона бриллиантов', w - this.pad.r - 6, this.#y(0, h) - 8);

    ctx.lineWidth = 1;
    ctx.strokeStyle = grid;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (const t of [0, 25, 50, 75, 100]) {
      const y = Math.round(this.#y(t, h)) + 0.5;
      ctx.beginPath();
      ctx.moveTo(this.pad.l, y);
      ctx.lineTo(w - this.pad.r, y);
      ctx.strokeStyle = t === 0 ? axis : grid;
      ctx.stroke();
      ctx.fillText(String(t), this.pad.l - 8, y);
    }
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    for (const t of niceLogTicks(this.maxDemand)) {
      const x = Math.round(this.#x(t, w)) + 0.5;
      ctx.beginPath();
      ctx.moveTo(x, this.pad.t);
      ctx.lineTo(x, this.#y(0, h));
      ctx.strokeStyle = grid;
      ctx.stroke();
      ctx.fillText(compact(t).replace(' тыс.', 'K').replace(' млн', 'M'), x, this.#y(0, h) + 8);
    }

    ctx.fillStyle = cssVar(this.root, '--context');
    for (const n of this.context) {
      ctx.beginPath();
      ctx.arc(this.#x(n.demand.buyer, w), this.#y(n.competition.index, h), 2, 0, Math.PI * 2);
      ctx.fill();
    }
    this.screen = [];
    const order = { watch: 0, check: 1, diamond: 2 };
    const sorted = [...this.points].filter((n) => n.cls in CLASS_VAR).sort((a, b) => order[a.cls] - order[b.cls]);
    for (const n of sorted) {
      const x = this.#x(n.demand.buyer, w);
      const y = this.#y(n.competition.index, h);
      this.screen.push({ n, x, y });
      ctx.beginPath();
      ctx.arc(x, y, 4, 0, Math.PI * 2);
      ctx.fillStyle = cssVar(this.root, CLASS_VAR[n.cls]);
      ctx.strokeStyle = surface;
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.fill();
    }
    if (this.hover) {
      const { x, y } = this.hover;
      ctx.beginPath();
      ctx.arc(x, y, 7, 0, Math.PI * 2);
      ctx.strokeStyle = cssVar(this.root, '--ink');
      ctx.lineWidth = 2;
      ctx.stroke();
    }
  }

  #nearest(e) {
    const rect = this.canvas.getBoundingClientRect();
    const px = e.clientX - rect.left;
    const py = e.clientY - rect.top;
    let best = null;
    let bestD = 24 * 24; // цель наведения не меньше 24px
    for (const p of this.screen ?? []) {
      const d = (p.x - px) ** 2 + (p.y - py) ** 2;
      if (d < bestD) {
        bestD = d;
        best = p;
      }
    }
    return best;
  }

  #onMove(e) {
    this.#setHover(this.#nearest(e));
  }

  #setHover(p) {
    if (p?.n === this.hover?.n) return;
    this.hover = p;
    this.draw();
    if (!p) {
      this.tip.hidden = true;
      return;
    }
    const { n } = p;
    this.tip.replaceChildren();
    const strong = document.createElement('strong');
    strong.textContent = n.name;
    const line = document.createElement('span');
    line.textContent = `спрос ${num(n.demand.buyer)}/мес · конкуренция ${Math.round(n.competition.index)}`;
    const line2 = document.createElement('span');
    line2.textContent = `чек ${rubRange(n.ticket?.min, n.ticket?.max)}`;
    this.tip.append(strong, line, line2);
    this.tip.hidden = false;
    const w = this.canvas.clientWidth;
    const left = Math.min(Math.max(p.x - 90, 0), w - 180);
    this.tip.style.transform = `translate(${left}px, ${Math.max(p.y - 78, 0)}px)`;
  }

  #onClick(e) {
    const p = this.#nearest(e);
    if (p) this.onOpen(p.n.id);
  }
}

// --- Спрос по месяцам ----------------------------------------------------------------------

export function monthLabel(startIso, i) {
  const [y, m] = startIso.split('-').map(Number);
  const idx = m - 1 + i;
  return `${MONTHS[idx % 12]} ${y + Math.floor(idx / 12)}`;
}

export function sparkline(container, months, startIso) {
  const W = 320;
  const H = 96;
  const pad = { l: 4, r: 8, t: 10, b: 18 };
  const max = Math.max(...months, 1);
  const x = (i) => pad.l + (i / (months.length - 1)) * (W - pad.l - pad.r);
  const y = (v) => pad.t + (1 - v / max) * (H - pad.t - pad.b);
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('class', 'spark');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Спрос по месяцам за два года');
  const pts = months.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`);
  const area = document.createElementNS(ns, 'path');
  area.setAttribute('d', `M${x(0)},${y(0)} L${pts.join(' L')} L${x(months.length - 1)},${y(0)} Z`);
  area.setAttribute('class', 'spark-area');
  const base = document.createElementNS(ns, 'line');
  base.setAttribute('x1', pad.l);
  base.setAttribute('x2', W - pad.r);
  base.setAttribute('y1', y(0));
  base.setAttribute('y2', y(0));
  base.setAttribute('class', 'spark-base');
  const line = document.createElementNS(ns, 'polyline');
  line.setAttribute('points', pts.join(' '));
  line.setAttribute('class', 'spark-line');
  const cross = document.createElementNS(ns, 'line');
  cross.setAttribute('class', 'spark-cross');
  cross.setAttribute('y1', pad.t);
  cross.setAttribute('y2', y(0));
  cross.style.display = 'none';
  const dot = document.createElementNS(ns, 'circle');
  dot.setAttribute('r', 4);
  dot.setAttribute('class', 'spark-dot');
  const last = months.length - 1;
  dot.setAttribute('cx', x(last));
  dot.setAttribute('cy', y(months[last]));
  for (const [i, label] of [[0, monthLabel(startIso, 0)], [last, monthLabel(startIso, last)]]) {
    const t = document.createElementNS(ns, 'text');
    t.setAttribute('x', x(i));
    t.setAttribute('y', H - 3);
    t.setAttribute('text-anchor', i === 0 ? 'start' : 'end');
    t.setAttribute('class', 'spark-label');
    t.textContent = label;
    svg.append(t);
  }
  svg.append(area, base, line, cross, dot);
  const tip = document.createElement('div');
  tip.className = 'spark-tip';
  tip.hidden = true;
  const move = (e) => {
    const r = svg.getBoundingClientRect();
    const rel = ((e.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(last, Math.round(((rel - pad.l) / (W - pad.l - pad.r)) * last)));
    cross.setAttribute('x1', x(i));
    cross.setAttribute('x2', x(i));
    cross.style.display = '';
    dot.setAttribute('cx', x(i));
    dot.setAttribute('cy', y(months[i]));
    tip.textContent = '';
    const b = document.createElement('strong');
    b.textContent = num(months[i]);
    tip.append(b, ` · ${monthLabel(startIso, i)}`);
    tip.hidden = false;
    tip.style.left = `${(x(i) / W) * 100}%`;
  };
  svg.addEventListener('pointermove', move);
  svg.addEventListener('pointerdown', move);
  svg.addEventListener('pointerleave', () => {
    cross.style.display = 'none';
    tip.hidden = true;
    dot.setAttribute('cx', x(last));
    dot.setAttribute('cy', y(months[last]));
  });
  container.replaceChildren(svg, tip);
}
