import assert from 'node:assert/strict';
import test from 'node:test';
import { confirmSymmetryHeatmap, configureSymmetryMapControls, resetSymmetryMap } from '../web/dist/app/cleaning-symmetry-map.mjs';

type Point3 = [number, number, number];
type Axis = { origin: Point3; direction: Point3; directions: [Point3, Point3] | null };

const axis: Axis = {
  origin: [1, 2, 3] as [number, number, number],
  direction: [0, 0, 1] as [number, number, number],
  directions: [[1, 0, 0], [0, 1, 0]] as [[number, number, number], [number, number, number]],
};

function viewer(overrides: Partial<{
  scanUnits: string;
  scanSamplingResolution: number | null;
  symmetryAxis: Axis | null;
}> = {}) {
  const calls: unknown[] = [];
  return {
    calls,
    scanUnits: overrides.scanUnits ?? 'mm',
    scanSamplingResolution: overrides.scanSamplingResolution === undefined ? 0.1 : overrides.scanSamplingResolution,
    symmetryAxis: overrides.symmetryAxis === undefined ? axis : overrides.symmetryAxis,
    setSymmetryHeatmap(value: unknown) { calls.push(value); },
  };
}

test('builds a mirror plane map with reviewed exclusions', () => {
  const target = viewer();
  const exclusions = [{ center: [4, 5, 6], radius: 2 }];

  assert.equal(confirmSymmetryHeatmap(
    { kind: 'MIRROR_PLANE' }, target, exclusions, { point: [0, 0, 0], normal: [1, 0, 0] },
  ), null);
  assert.deepEqual(target.calls, [{
    mode: 'MIRROR_PLANE', exclusions, plane: { point: [0, 0, 0], normal: [1, 0, 0] },
  }]);
});

test('builds cross and rotational maps from the active viewer axis', () => {
  const cross = viewer();
  assert.equal(confirmSymmetryHeatmap({ kind: 'MIRROR_CROSS' }, cross, [], { point: null, normal: null }), null);
  assert.deepEqual(cross.calls[0], {
    mode: 'MIRROR_CROSS', exclusions: [], cross: { origin: axis.origin, normals: axis.directions },
  });

  const rotational = viewer();
  assert.equal(confirmSymmetryHeatmap({ kind: 'ROTATIONAL_AXIS' }, rotational, [], { point: null, normal: null }), null);
  assert.deepEqual(rotational.calls[0], {
    mode: 'ROTATIONAL_AXIS', exclusions: [], axis: { origin: axis.origin, direction: axis.direction },
  });
});

test('requires a calibrated scan and a ready symmetry axis', () => {
  assert.equal(confirmSymmetryHeatmap({ kind: 'MIRROR_PLANE' }, viewer({ scanUnits: 'source' }), [], { point: null, normal: null }),
    'app.confirmSymmetryMap.confirm.scale.in.mm.and.load.a.scan');
  assert.equal(confirmSymmetryHeatmap({ kind: 'MIRROR_PLANE' }, viewer({ scanSamplingResolution: null }), [], { point: null, normal: null }),
    'app.confirmSymmetryMap.confirm.scale.in.mm.and.load.a.scan');
  assert.equal(confirmSymmetryHeatmap({ kind: 'MIRROR_CROSS' }, viewer({ symmetryAxis: { ...axis, directions: null } }), [], { point: null, normal: null }),
    'app.confirmSymmetryMap.the.symmetry.cross.is.not.ready');
  assert.equal(confirmSymmetryHeatmap({ kind: 'ROTATIONAL_AXIS' }, viewer({ symmetryAxis: null }), [], { point: null, normal: null }),
    'app.confirmSymmetryMap.the.symmetry.axis.is.not.ready');
});

test('returns viewer errors for the existing localized review message path', () => {
  const target = viewer();
  target.setSymmetryHeatmap = () => { throw new Error('viewer rejected map'); };

  assert.equal(confirmSymmetryHeatmap({ kind: 'MIRROR_PLANE' }, target, [], { point: null, normal: null }),
    'viewer rejected map');
});

test('shows symmetry controls only for supported proposal kinds', () => {
  for (const kind of ['MIRROR_PLANE', 'MIRROR_CROSS', 'ROTATIONAL_AXIS']) {
    const controls = { hidden: true };
    const confirmation = { checked: true };
    let clears = 0;
    configureSymmetryMapControls(kind, controls, confirmation, { clearSymmetryHeatmap: () => { clears++; } });
    assert.equal(controls.hidden, false);
    assert.equal(confirmation.checked, true);
    assert.equal(clears, 0);
  }
});

test('hides unsupported symmetry controls and clears stale map confirmation', () => {
  const controls = { hidden: false };
  const confirmation = { checked: true };
  let clears = 0;
  configureSymmetryMapControls('REMOVE_COMPONENT', controls, confirmation, { clearSymmetryHeatmap: () => { clears++; } });
  assert.equal(controls.hidden, true);
  assert.equal(confirmation.checked, false);
  assert.equal(clears, 1);
});

test('reset clears confirmation and viewer heatmap', () => {
  const confirmation = { checked: true };
  let clears = 0;
  resetSymmetryMap(confirmation, { clearSymmetryHeatmap: () => { clears++; } });
  assert.equal(confirmation.checked, false);
  assert.equal(clears, 1);
});
