import assert from 'node:assert/strict';
import test from 'node:test';

import {
  applyFilters, countByClass, DEFAULT_FILTERS, demandToSlider, filtersFromHash, filtersToHash, matchesQuery,
  roundNice, searchText, sliderToDemand,
} from '../../site/lib/filters.js';

function niche(id, extra = {}) {
  return {
    id, name: `Ниша ${id}`, query: `ниша ${id}`, sphere: 's1', cls: 'diamond', score: 50,
    demand: { buyer: 1000 }, competition: { index: 30 }, ticket: { typ: 5000 }, ...extra,
  };
}

const base = { ...DEFAULT_FILTERS, spheres: [] };

test('tab filter separates classes and hides non-services by default', () => {
  const list = [niche('a'), niche('b', { cls: 'check' }), niche('c', { cls: 'other' }), niche('d', { cls: 'crowded' })];
  assert.deepEqual(applyFilters(list, { ...base, tab: 'diamond' }).map((n) => n.id), ['a']);
  assert.deepEqual(applyFilters(list, { ...base, tab: 'check' }).map((n) => n.id), ['b']);
  assert.deepEqual(applyFilters(list, { ...base, tab: 'all' }).map((n) => n.id).sort(), ['a', 'b', 'd']);
  assert.deepEqual(applyFilters(list, { ...base, tab: 'all', showOther: true }).length, 4);
});

test('numeric filters are inclusive bounds', () => {
  const list = [
    niche('low', { demand: { buyer: 99 } }),
    niche('ok', { demand: { buyer: 100 }, competition: { index: 40 } }),
    niche('hot', { competition: { index: 41 } }),
    niche('cheap', { ticket: { typ: 999 } }),
    niche('noprice', { ticket: null }),
  ];
  const out = applyFilters(list, { ...base, minDemand: 100, maxCompetition: 40, minTicket: 1000 }).map((n) => n.id);
  assert.deepEqual(out, ['ok']);
  // без порога по чеку ниши без цены не отбрасываются
  assert.ok(applyFilters(list, base).some((n) => n.id === 'noprice'));
});

test('sphere, license and plan filters', () => {
  const list = [
    niche('a', { sphere: 's1', plan: { license_required: true, expert: true } }),
    niche('b', { sphere: 's2', plan: { license_required: false, expert: true } }),
    niche('c', { sphere: 's2', plan: { expert: false } }),
  ];
  assert.deepEqual(applyFilters(list, { ...base, spheres: ['s2'] }).map((n) => n.id).sort(), ['b', 'c']);
  assert.deepEqual(applyFilters(list, { ...base, noLicense: true }).map((n) => n.id).sort(), ['b', 'c']);
  // «только с планом» — только с экспертной разметкой, типовой план по сфере не считается
  assert.deepEqual(applyFilters(list, { ...base, withPlan: true }).map((n) => n.id).sort(), ['a', 'b']);
});

test('search matches every word across name, tails and sphere label, ignoring ё', () => {
  const list = [
    niche('a', { name: 'Ремонт кофемашин', tails: [['ремонт кофемашин delonghi', 10]] }),
    niche('b', { name: 'Перетяжка мебели', sphere: 's2' }),
  ];
  const labels = { s1: 'Ремонт техники', s2: 'Мебель и полы' };
  assert.deepEqual(applyFilters(list, { ...base, query: 'кофе DeLonghi' }, labels).map((n) => n.id), ['a']);
  assert.deepEqual(applyFilters(list, { ...base, query: 'мебель' }, labels).map((n) => n.id), ['b']);
  assert.equal(applyFilters(list, { ...base, query: 'кофе мебель' }, labels).length, 0);
  assert.ok(matchesQuery(searchText({ name: 'Ёлки' }), 'елки'));
});

test('sorts are stable by name on ties and handle missing values', () => {
  const list = [
    niche('b', { score: 10, ticket: null }),
    niche('a', { score: 10, ticket: { typ: 100 } }),
    niche('c', { score: 90, competition: { index: 5 } }),
  ];
  assert.deepEqual(applyFilters(list, base).map((n) => n.id), ['c', 'a', 'b']);
  assert.deepEqual(applyFilters(list, { ...base, sort: 'competition' }).map((n) => n.id), ['c', 'a', 'b']);
  assert.deepEqual(applyFilters(list, { ...base, sort: 'ticket' }).map((n) => n.id), ['c', 'a', 'b']);
});

test('speed sort puts niches without a plan last', () => {
  const list = [niche('slow', { plan: { first_money_days: 30 } }), niche('none'), niche('fast', { plan: { first_money_days: 3 } })];
  assert.deepEqual(applyFilters(list, { ...base, sort: 'speed' }).map((n) => n.id), ['fast', 'slow', 'none']);
});

test('countByClass counts every class', () => {
  const counts = countByClass([niche('a'), niche('b', { cls: 'other' }), niche('c', { cls: 'other' })]);
  assert.equal(counts.diamond, 1);
  assert.equal(counts.other, 2);
  assert.equal(counts.check, 0);
});

test('demand slider is logarithmic and round-trips approximately', () => {
  assert.equal(sliderToDemand(0, 100000), 0);
  assert.equal(sliderToDemand(100, 100000), 100000);
  assert.equal(sliderToDemand(50, 10000), 100);
  assert.equal(demandToSlider(0, 10000), 0);
  assert.equal(demandToSlider(100, 10000), 50);
  assert.equal(demandToSlider(10 ** 9, 10000), 100);
  assert.equal(roundNice(1234), 1200);
  assert.equal(roundNice(7), 7);
});

test('hash round-trip keeps only non-default values', () => {
  const f = { ...base, tab: 'check', spheres: ['s1', 's2'], minDemand: 300, noLicense: true, query: 'ремонт' };
  const hash = filtersToHash(f, 'n42');
  assert.ok(!hash.includes('sort='));
  const back = filtersFromHash(`#${hash}`);
  assert.equal(back.openId, 'n42');
  assert.deepEqual(back.filters, f);
  assert.equal(filtersToHash(base), '');
});

test('hash parsing rejects junk values', () => {
  const { filters } = filtersFromHash('#tab=evil&sort=nope&minDemand=abc&noLicense=1');
  assert.equal(filters.tab, DEFAULT_FILTERS.tab);
  assert.equal(filters.sort, DEFAULT_FILTERS.sort);
  assert.equal(filters.minDemand, 0);
  assert.equal(filters.noLicense, false);
});
