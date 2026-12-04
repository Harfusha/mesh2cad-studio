import assert from 'node:assert/strict';
import { test } from 'node:test';
import { copilotDisplayValue } from '../web/app/copilot-display-value.mts';

test('copilot display preserves strings and serializes other JSON values', () => {
  assert.equal(copilotDisplayValue('already readable'), 'already readable');
  assert.equal(copilotDisplayValue({ value: 3 }), '{"value":3}');
  assert.equal(copilotDisplayValue(null), 'null');
});

test('copilot display preserves JSON stringify undefined behavior', () => {
  assert.equal(copilotDisplayValue(undefined), undefined);
});
