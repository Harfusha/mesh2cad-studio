import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatCleanVector } from '../web/app/clean-vector-format.mts';

test('clean vector formatting uses the active locale and three fractional digits', () => {
  assert.equal(formatCleanVector([1.23456, 2], () => 'en-US', () => 'unknown'), '1.235, 2');
  assert.equal(formatCleanVector([1.5, 2.25], () => 'de-DE', () => 'unknown'), '1,5, 2,25');
});

test('clean vector fallback stays lazy', () => {
  let localeReads = 0;
  assert.equal(formatCleanVector(null, () => { localeReads += 1; return 'en-US'; }, () => 'unknown'), 'unknown');
  assert.equal(localeReads, 0);
});
