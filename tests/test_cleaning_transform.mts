import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
type Api = { rotateVector(vector: unknown, anglesDegrees: unknown): Point3 };
interface Context extends vm.Context { Scan2CADCleanMath?: Api }

const context = {} as Context;
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/cleaning-transform.js'), 'utf8'), context);
const cleanMath = context['Scan2CADCleanMath']
  ?? (() => { throw new Error('Cleaning transform module failed to load'); })();

test('rotates vectors around X, Y and Z in the established order', () => {
  const aroundX = cleanMath.rotateVector([0, 1, 0], [90, 0, 0]);
  const aroundY = cleanMath.rotateVector([1, 0, 0], [0, 90, 0]);
  const aroundZ = cleanMath.rotateVector([1, 0, 0], [0, 0, 90]);
  assert.ok(Math.abs(aroundX[0]) < 1e-12 && Math.abs(aroundX[1]) < 1e-12 && Math.abs(aroundX[2] - 1) < 1e-12);
  assert.ok(Math.abs(aroundY[0]) < 1e-12 && Math.abs(aroundY[1]) < 1e-12 && Math.abs(aroundY[2] + 1) < 1e-12);
  assert.ok(Math.abs(aroundZ[0]) < 1e-12 && Math.abs(aroundZ[1] - 1) < 1e-12 && Math.abs(aroundZ[2]) < 1e-12);
});

test('rejects malformed or non-finite vectors and angles', () => {
  assert.throws(() => cleanMath.rotateVector([1, 2], [0, 0, 0]), /three finite numbers/);
  assert.throws(() => cleanMath.rotateVector([1, 2, Infinity], [0, 0, 0]), /three finite numbers/);
  assert.throws(() => cleanMath.rotateVector([1, 2, 3], [0, NaN, 0]), /three finite numbers/);
});

test('loads cleaning transforms before app code and removes the JavaScript helper', () => {
  const html = readFileSync(path.resolve('web/index.html'), 'utf8');
  const transformIndex = html.indexOf('dist/cleaning-transform.js');
  const appIndex = html.indexOf('/studio/app.js');
  assert.ok(transformIndex >= 0 && appIndex > transformIndex);
  const app = readFileSync(path.resolve('web/app.js'), 'utf8');
  assert.doesNotMatch(app, /function\s+rotateCleanVector\s*\(/);
  assert.equal((app.match(/Scan2CADCleanMath\.rotateVector/g) ?? []).length, 5);
});
