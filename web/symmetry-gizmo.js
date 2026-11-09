(function(root) {
  const cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
  const normalize = vector => {
    const length = Math.hypot(...vector);
    if (!Number.isFinite(length) || length === 0) throw new Error('Osa musí mít nenulový směr.');
    return vector.map(value => value / length);
  };

  function buildAxisGizmoSegments(origin, direction, gizmo, radius, directions = null) {
    if (!Array.isArray(origin) || origin.length !== 3 || origin.some(value => !Number.isFinite(value)))
      throw new Error('Střed osy musí mít tři konečné souřadnice.');
    if (!Number.isFinite(radius) || radius <= 0) throw new Error('Velikost osy musí být kladná.');
    const axis = normalize(direction);
    if (gizmo === 'line') return [[
      origin.map((value, i) => value - axis[i] * radius),
      origin.map((value, i) => value + axis[i] * radius),
    ]];
    if (gizmo !== 'cross') throw new Error('Neznámý typ osy.');

    const helper = Math.abs(axis[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0];
    let first = normalize(cross(axis, helper));
    let second = normalize(cross(axis, first));
    if (directions !== null) {
      if (!Array.isArray(directions) || directions.length !== 2 ||
          directions.some(v => !Array.isArray(v) || v.length !== 3 || v.some(x => !Number.isFinite(x))))
        throw new Error('Kříž vyžaduje dva konečné směry.');
      [first, second] = directions.map(normalize);
      const dot = (a, b) => a.reduce((sum, x, i) => sum + x * b[i], 0);
      if (Math.abs(dot(first, second)) > 1e-6 || Math.abs(dot(first, axis)) > 1e-6 || Math.abs(dot(second, axis)) > 1e-6)
        throw new Error('Směry kříže musí být kolmé.');
    }
    return [first, second].map(vector => [
      origin.map((value, i) => value - vector[i] * radius),
      origin.map((value, i) => value + vector[i] * radius),
    ]);
  }

  const api = { buildAxisGizmoSegments };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.Scan2CADSymmetryGizmo = api;
})(typeof window !== 'undefined' ? window : globalThis);
