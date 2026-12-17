import assert from 'node:assert/strict';
import test from 'node:test';

import { compact, competitionLevel, normalize, num, pct, plural, rubRange, rubShort } from '../../site/lib/format.js';

test('num groups thousands with spaces and handles missing values', () => {
  assert.equal(num(1234567).replace(/\s/g, ' '), '1 234 567');
  assert.equal(num(null), '—');
  assert.equal(num(Number.NaN), '—');
});

test('compact keeps small numbers whole and shortens large ones', () => {
  assert.equal(compact(9999).replace(/\s/g, ' '), '9 999');
  assert.equal(compact(12500), '13 тыс.');
  assert.equal(compact(675675), '676 тыс.');
  assert.equal(compact(2_500_000), '2,5 млн');
  assert.equal(compact(3_000_000), '3 млн');
});

test('plural picks the right Russian form', () => {
  const forms = ['ниша', 'ниши', 'ниш'];
  assert.deepEqual([1, 2, 5, 11, 12, 21, 22, 25, 111, 101].map((n) => plural(n, forms)),
    ['ниша', 'ниши', 'ниш', 'ниш', 'ниш', 'ниша', 'ниши', 'ниш', 'ниш', 'ниша']);
});

test('rubRange collapses equal and missing bounds', () => {
  assert.equal(rubRange(null, null), '—');
  assert.equal(rubRange(3000, 3000).replace(/\s/g, ' '), '3 000 ₽');
  assert.equal(rubRange(null, 5000).replace(/\s/g, ' '), '5 000 ₽');
  assert.equal(rubRange(1500, 25000).replace(/\s/g, ' '), '1 500 ₽–25 тыс. ₽');
  assert.equal(rubRange(100000, 1500000).replace(/\s/g, ' '), '100 тыс. ₽–1,5 млн ₽');
});

test('pct signs positive values', () => {
  assert.equal(pct(0.123), '+12%');
  assert.equal(pct(-0.05), '-5%');
  assert.equal(pct(null), '—');
});

test('competitionLevel thresholds', () => {
  assert.deepEqual([0, 34.9, 35, 54.9, 55, 74.9, 75, 100, null].map(competitionLevel),
    ['низкая', 'низкая', 'умеренная', 'умеренная', 'высокая', 'высокая', 'перегрето', 'перегрето', 'нет данных']);
});

test('normalize lowercases, folds ё and squeezes spaces', () => {
  assert.equal(normalize('  Ёлки   ПАЛКИ '), 'елки палки');
  assert.equal(normalize(undefined), '');
});

test('rubShort compacts large sums', () => {
  assert.equal(rubShort(null), '—');
  assert.equal(rubShort(3500).replace(/\s/g, ' '), '3 500 ₽');
  assert.equal(rubShort(45000).replace(/\s/g, ' '), '45 тыс. ₽');
  assert.equal(rubShort(18_000_000), '18 млн ₽');
});
