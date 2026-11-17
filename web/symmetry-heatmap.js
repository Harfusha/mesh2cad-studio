(()=>{
'use strict';

const MAX_POINTS = 5000;
const MAX_EXCLUSIONS = 64;

function fail(code) { throw new Error(`SYMMETRY_HEATMAP_${code}`); }
function vector3(value) { return Array.isArray(value) && value.length === 3 && value.every(Number.isFinite); }
function add(a, b) { return a.map((value, i) => value + b[i]); }
function sub(a, b) { return a.map((value, i) => value - b[i]); }
function dot(a, b) { return a.reduce((sum, value, i) => sum + value * b[i], 0); }
function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
function unit(value) {
  if (!vector3(value)) fail('INVALID_AXIS');
  const length = Math.hypot(...value);
  if (!Number.isFinite(length) || length < 1e-12) fail('INVALID_AXIS');
  return value.map(item => item / length);
}
function excluded(point, exclusions) {
  return exclusions.some(region => Math.hypot(...sub(point, region.center)) <= region.radius);
}
function key(point, cellSize) { return point.map(value => Math.floor(value / cellSize)).join(':'); }
function makeGrid(points, indices, cellSize) {
  const grid = new Map();
  for (const index of indices) {
    const cell = key(points[index], cellSize);
    const bucket = grid.get(cell);
    if (bucket) bucket.push(index);
    else grid.set(cell, [index]);
  }
  return grid;
}
function nearestWithin(points, grid, query, cellSize, radius) {
  // shortcut: matches beyond twice sample spacing stay unknown; upgrade with denser measured sampling.
  const center = query.map(value => Math.floor(value / cellSize));
  let nearest = Infinity;
  for (let x = -1; x <= 1; x++) for (let y = -1; y <= 1; y++) for (let z = -1; z <= 1; z++) {
    const bucket = grid.get(`${center[0] + x}:${center[1] + y}:${center[2] + z}`);
    if (!bucket) continue;
    for (const index of bucket) nearest = Math.min(nearest, Math.hypot(...sub(points[index], query)));
  }
  return nearest <= radius ? nearest : null;
}
function reflect(point, origin, normal) {
  const distance = dot(sub(point, origin), normal);
  return sub(point, normal.map(value => 2 * distance * value));
}
function planeValues(points, origin, normal, usable, radius) {
  const positive = [], negative = [], values = Array(points.length).fill(null);
  for (let index = 0; index < points.length; index++) {
    if (!usable[index]) continue;
    const distance = dot(sub(points[index], origin), normal);
    if (Math.abs(distance) <= 1e-9) values[index] = 0;
    else if (distance > 0) positive.push(index);
    else negative.push(index);
  }
  const cellSize = radius;
  const positiveGrid = makeGrid(points, positive, cellSize), negativeGrid = makeGrid(points, negative, cellSize);
  for (const index of positive) {
    const distance = nearestWithin(points, negativeGrid, reflect(points[index], origin, normal), cellSize, radius);
    if (distance !== null) values[index] = distance;
  }
  for (const index of negative) {
    const distance = nearestWithin(points, positiveGrid, reflect(points[index], origin, normal), cellSize, radius);
    if (distance !== null) values[index] = distance;
  }
  return values;
}
function crossValues(points, cross, usable, radius) {
  if (!vector3(cross?.origin) || !Array.isArray(cross.normals) || cross.normals.length !== 2) fail('INVALID_AXIS');
  const normals = cross.normals.map(unit);
  if (Math.abs(dot(normals[0], normals[1])) > 1e-3) fail('INVALID_AXIS');
  const first = planeValues(points, cross.origin, normals[0], usable, radius);
  const second = planeValues(points, cross.origin, normals[1], usable, radius);
  return first.map((value, index) => value === null || second[index] === null ? null : Math.max(value, second[index]));
}
function rotationalValues(points, axis, usable, radius) {
  if (!vector3(axis?.origin)) fail('INVALID_AXIS');
  const direction = unit(axis.direction);
  const reference = Math.abs(direction[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
  const u = unit(cross(direction, reference)), v = cross(direction, u);
  const local = points.map(point => {
    const offset = sub(point, axis.origin);
    return [dot(offset, u), dot(offset, v), dot(offset, direction)];
  });
  const sectors = [[], [], [], []];
  for (let index = 0; index < points.length; index++) {
    if (!usable[index]) continue;
    const angle = (Math.atan2(local[index][1], local[index][0]) + 2 * Math.PI) % (2 * Math.PI);
    sectors[Math.floor(angle / (Math.PI / 2)) % 4].push(index);
  }
  const grids = sectors.map(indices => makeGrid(points, indices, radius));
  const values = Array(points.length).fill(null);
  for (let index = 0; index < points.length; index++) {
    if (!usable[index]) continue;
    const [x, y, z] = local[index];
    const next = add(axis.origin, add(u.map(value => value * -y), add(v.map(value => value * x), direction.map(value => value * z))));
    const previous = add(axis.origin, add(u.map(value => value * y), add(v.map(value => value * -x), direction.map(value => value * z))));
    const angle = (Math.atan2(y, x) + 2 * Math.PI) % (2 * Math.PI);
    const sector = Math.floor(angle / (Math.PI / 2)) % 4;
    const nextDistance = nearestWithin(points, grids[(sector + 1) % 4], next, radius, radius);
    const previousDistance = nearestWithin(points, grids[(sector + 3) % 4], previous, radius, radius);
    if (nextDistance !== null && previousDistance !== null) values[index] = Math.max(nextDistance, previousDistance);
  }
  return values;
}
function buildSymmetryHeatmap(points, options) {
  if (!Array.isArray(points) || points.length > MAX_POINTS) fail('TOO_MANY_POINTS');
  if (points.some(point => !vector3(point))) fail('INVALID_POINTS');
  if (!Number.isFinite(options?.scaleMmPerUnit) || options.scaleMmPerUnit <= 0) fail('CALIBRATION_REQUIRED');
  if (!Number.isFinite(options.samplingResolutionMm) || options.samplingResolutionMm <= 0) fail('RESOLUTION_REQUIRED');
  const exclusions = options.exclusions ?? [];
  if (!Array.isArray(exclusions) || exclusions.length > MAX_EXCLUSIONS || exclusions.some(region =>
    !vector3(region?.center) || !Number.isFinite(region.radius) || region.radius <= 0)) fail('INVALID_EXCLUSIONS');
  const supportRadius = 2 * options.samplingResolutionMm / options.scaleMmPerUnit;
  if (!Number.isFinite(supportRadius) || supportRadius <= 0) fail('INVALID_RESOLUTION');
  const usable = points.map(point => !excluded(point, exclusions));
  let values;
  if (options.mode === 'MIRROR_PLANE') {
    if (!vector3(options.plane?.point)) fail('INVALID_AXIS');
    values = planeValues(points, options.plane.point, unit(options.plane.normal), usable, supportRadius);
  } else if (options.mode === 'MIRROR_CROSS') {
    values = crossValues(points, options.cross, usable, supportRadius);
  } else if (options.mode === 'ROTATIONAL_AXIS') {
    values = rotationalValues(points, options.axis, usable, supportRadius);
  } else fail('INVALID_MODE');
  const deviationMm = values.map(value => value === null ? null : Number((value * options.scaleMmPerUnit).toFixed(6)));
  const measured = deviationMm.filter(value => value !== null);
  return {
    mode: options.mode,
    deviationMm,
    measuredCount: measured.length,
    unknownCount: deviationMm.length - measured.length,
    legend: {
      unit: 'mm',
      minMm: measured.length ? Math.min(...measured) : null,
      maxMm: measured.length ? Math.max(...measured) : null,
    },
  };
}

const api = { buildSymmetryHeatmap };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
if (typeof window !== 'undefined') window.Scan2CADSymmetryHeatmap = api;
})();
