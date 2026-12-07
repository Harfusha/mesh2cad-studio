import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { rotateVector } from '../web/app/cleaning-transform.mts';

test('rotates vectors around X, Y and Z in the established order', () => {
  const aroundX = rotateVector([0, 1, 0], [90, 0, 0]);
  const aroundY = rotateVector([1, 0, 0], [0, 90, 0]);
  const aroundZ = rotateVector([1, 0, 0], [0, 0, 90]);
  assert.ok(Math.abs(aroundX[0]) < 1e-12 && Math.abs(aroundX[1]) < 1e-12 && Math.abs(aroundX[2] - 1) < 1e-12);
  assert.ok(Math.abs(aroundY[0]) < 1e-12 && Math.abs(aroundY[1]) < 1e-12 && Math.abs(aroundY[2] + 1) < 1e-12);
  assert.ok(Math.abs(aroundZ[0]) < 1e-12 && Math.abs(aroundZ[1] - 1) < 1e-12 && Math.abs(aroundZ[2]) < 1e-12);
});

test('rejects malformed or non-finite vectors and angles', () => {
  assert.throws(() => rotateVector([1, 2], [0, 0, 0]), /three finite numbers/);
  assert.throws(() => rotateVector([1, 2, Infinity], [0, 0, 0]), /three finite numbers/);
  assert.throws(() => rotateVector([1, 2, 3], [0, NaN, 0]), /three finite numbers/);
});

test('imports cleaning transforms as a strict TypeScript module', () => {
  const html = readFileSync(path.resolve('web/index.html'), 'utf8');
  assert.equal(html.includes('dist/cleaning-transform.js'), false);
  const app = readFileSync(path.resolve('web/app.js'), 'utf8');
  assert.match(app, /import \{ rotateVector \} from '\.\/dist\/app\/cleaning-transform\.mjs'/);
  assert.match(app, /import \{ buildCleaningResumeRequest \} from '\.\/dist\/app\/cleaning-resume-request\.mjs'/);
  assert.match(app, /buildCleaningResumeRequest\(input,[\s\S]*?rotateVector\);/);
  const resume = readFileSync(path.resolve('web/app/cleaning-resume-request.mts'), 'utf8');
  assert.equal((resume.match(/\brotateVector\(/g) ?? []).length, 3);
});
