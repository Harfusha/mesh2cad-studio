(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Scan2CADViewerPicking = api;
})(typeof globalThis !== 'undefined' ? globalThis : null, function () {
  function pickProjectedPoint(points, project, x, y, radius) {
    let nearest = Infinity;
    const hits = [];
    for (const point of points) {
      const [px, py, depth] = project(point);
      if (![px, py, depth].every(Number.isFinite) || depth <= 0) continue;
      const distance = Math.hypot(px - x, py - y);
      if (distance <= radius) { hits.push({point, distance, depth}); nearest = Math.min(nearest, distance); }
    }
    let best = null;
    for (const hit of hits) {
      if (hit.distance <= nearest + 2 && (!best || hit.depth < best.depth)) best = hit;
    }
    return best ? best.point : null;
  }
  return {pickProjectedPoint};
});
