(function(root) {
  function coordinateUnitLabel(coordinateSpace) {
    return coordinateSpace === 'MM' ? 'mm' : 'jednotky skenu';
  }

  function formatCaliperResult(distance, deltas, units) {
    const unit = units === 'mm' ? 'mm' : 'v jednotkách skenu';
    return `Odhad vzdálenosti: ${distance.toFixed(3)} ${unit} (rozdíly os: ${deltas.map(value => value.toFixed(2)).join(' × ')}).`;
  }

  function boundaryPointsForPreview(points, previewUnits, scale) {
    if (!Array.isArray(points) || points.length > 256 || !Number.isFinite(scale) || scale <= 0) throw Error('Neplatné podklady náhledu');
    const divisor = previewUnits === 'mm' ? 1 : scale;
    return points.map(point => {
      if (!Array.isArray(point) || point.length !== 3 || point.some(value => !Number.isFinite(value))) throw Error('Neplatné body náhledu');
      return point.map(value => value / divisor);
    });
  }

  const api = { coordinateUnitLabel, formatCaliperResult, boundaryPointsForPreview };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.Scan2CADCleaningUnits = api;
})(typeof window !== 'undefined' ? window : globalThis);
