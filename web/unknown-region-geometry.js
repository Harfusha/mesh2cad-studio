// Localized presentation uses the same service as the desktop shell.
(function(){
const { t, localizedError, getLocale, getIntlLocale, onLocaleChange, bindText, appendText, bindAttribute, bindMarkup, translatedOption, setupLocalization } = typeof module === 'object' && module.exports
  ? require('./app/i18n-core.js') : globalThis.Scan2CADI18n;
'use strict';

const EDGES = [
  [0, 1], [0, 2], [0, 4], [1, 3], [1, 5], [2, 3],
  [2, 6], [3, 7], [4, 5], [4, 6], [5, 7], [6, 7],
];

function boxEdges(region) {
  const validBounds = bounds => Array.isArray(bounds) && bounds.length === 3
    && bounds.every(Number.isFinite);
  if (!region || !validBounds(region.min) || !validBounds(region.max)
      || region.min.some((value, axis) => value > region.max[axis])) {
    throw localizedError(()=>(t("viewer.setUnknownRegions.invalid.unknown.region")));
  }
  const corners = Array.from({ length: 8 }, (_, bits) => [0, 1, 2].map(axis =>
    (bits & (1 << axis)) ? region.max[axis] : region.min[axis]));
  return EDGES.map(([start, end]) => [corners[start], corners[end]]);
}

function candidateUnknownRegions(doc) {
  const lineageRegions = doc?.lineage?.unknown_regions;
  if (Array.isArray(lineageRegions)) return lineageRegions;
  const validationRegions = doc?.validation?.unknown_regions;
  return Array.isArray(validationRegions) ? validationRegions : [];
}

function candidateObservedOpenBoundaries(doc) {
  const lineageBoundaries = doc?.lineage?.observed_open_boundaries;
  if (Array.isArray(lineageBoundaries)) return lineageBoundaries;
  const validationBoundaries = doc?.validation?.observed_open_boundaries;
  return Array.isArray(validationBoundaries) ? validationBoundaries : [];
}

const unknownRegionGeometryApi = { boxEdges, candidateUnknownRegions, candidateObservedOpenBoundaries };
if (typeof module !== 'undefined' && module.exports) module.exports = unknownRegionGeometryApi;
if (typeof window !== 'undefined') window.Scan2CADUnknownRegionGeometry = unknownRegionGeometryApi;

})();
