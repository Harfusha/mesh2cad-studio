// Localized presentation uses the same service as the desktop shell.
(function(){
const { t, localizedError, getLocale, getIntlLocale, onLocaleChange, bindText, appendText, bindAttribute, bindMarkup, translatedOption, setupLocalization } = typeof module === 'object' && module.exports
  ? require('./app/i18n-core.js') : globalThis.Scan2CADI18n;
(function(root) {
  function coordinateUnitLabel(coordinateSpace) {
    return coordinateSpace === 'MM' ? 'mm' : t("ui.span.scan.units");
  }

  function formatCaliperResult(distance, deltas, units) {
    const unit = units === 'mm' ? 'mm' : t("viewer.setPreview.in.scan.units");
    return t("cleaning.units.formatCaliperResult.estimated.distance.axis.differences",{p1:distance.toFixed(3),p2:unit,p3:deltas.map(value => value.toFixed(2)).join(' × ')});
  }

  function boundaryPointsForPreview(points, previewUnits, scale) {
    if (!Array.isArray(points) || points.length > 256 || !Number.isFinite(scale) || scale <= 0) throw localizedError(()=>(t("cleaning.units.boundaryPointsForPreview.invalid.preview.source")));
    const divisor = previewUnits === 'mm' ? 1 : scale;
    return points.map(point => {
      if (!Array.isArray(point) || point.length !== 3 || point.some(value => !Number.isFinite(value))) throw localizedError(()=>(t("cleaning.units.boundaryPointsForPreview.invalid.preview.points")));
      return point.map(value => value / divisor);
    });
  }

  const api = { coordinateUnitLabel, formatCaliperResult, boundaryPointsForPreview };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.Scan2CADCleaningUnits = api;
})(typeof window !== 'undefined' ? window : globalThis);

})();
