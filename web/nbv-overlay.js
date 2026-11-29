// Localized presentation uses the same service as the desktop shell.
(function(){
const { t, localizedError, getLocale, getIntlLocale, onLocaleChange, bindText, appendText, bindAttribute, bindMarkup, translatedOption, setupLocalization } = typeof module === 'object' && module.exports
  ? require('./app/i18n-core.js') : globalThis.Scan2CADI18n;
'use strict';

/**
 * 3D Next Best View (NBV) visualization and uncertainty heatmap utilities (§4.2 A-14, F-056).
 */

function computeNbvArrowGeometry(nbvData) {
  if (!nbvData || !Array.isArray(nbvData.position) || !Array.isArray(nbvData.look_at)) {
    throw localizedError(()=>(t("nbv.overlay.computeNbvArrowGeometry.invalid.next.view.data")));
  }

  if (nbvData.position.length !== 3 || !nbvData.position.every(Number.isFinite) ||
      nbvData.look_at.length !== 3 || !nbvData.look_at.every(Number.isFinite)) {
    throw localizedError(()=>(t("nbv.overlay.computeNbvArrowGeometry.invalid.next.view.data.coordinates.must.be.finite")));
  }

  const [px, py, pz] = nbvData.position;
  const [lx, ly, lz] = nbvData.look_at;

  const dx = lx - px;
  const dy = ly - py;
  const dz = lz - pz;
  const length = Math.sqrt(dx * dx + dy * dy + dz * dz);

  if (length < 1e-4) {
    throw localizedError(()=>(t("nbv.overlay.computeNbvArrowGeometry.the.view.direction.is.too.short")));
  }

  const ux = dx / length;
  const uy = dy / length;
  const uz = dz / length;

  // Arrow shaft: from position to 80% towards look_at
  const shaftEnd = [px + ux * length * 0.8, py + uy * length * 0.8, pz + uz * length * 0.8];

  // Orthogonal vector for arrowhead wings
  const headSize = Math.min(25.0, length * 0.15);
  let ox = -uy;
  let oy = ux;
  let oz = 0;
  const oLen = Math.sqrt(ox * ox + oy * oy + oz * oz);
  if (oLen < 1e-3) {
    ox = 1; oy = 0; oz = 0;
  } else {
    ox /= oLen; oy /= oLen; oz /= oLen;
  }

  const wing1 = [
    shaftEnd[0] - ux * headSize + ox * headSize * 0.5,
    shaftEnd[1] - uy * headSize + oy * headSize * 0.5,
    shaftEnd[2] - uz * headSize + oz * headSize * 0.5,
  ];
  const wing2 = [
    shaftEnd[0] - ux * headSize - ox * headSize * 0.5,
    shaftEnd[1] - uy * headSize - oy * headSize * 0.5,
    shaftEnd[2] - uz * headSize - oz * headSize * 0.5,
  ];

  return {
    shaft: [[px, py, pz], shaftEnd],
    head: [
      [shaftEnd, wing1],
      [shaftEnd, wing2],
      [wing1, wing2],
    ],
    target: [lx, ly, lz],
  };
}

function buildNbvLineSegments(nbvData) {
  const geom = computeNbvArrowGeometry(nbvData);
  const segments = [];
  segments.push(...geom.shaft[0], ...geom.shaft[1]);
  for (const [p1, p2] of geom.head) {
    segments.push(...p1, ...p2);
  }
  return segments;
}

function formatNbvGuidance(nbvData) {
  if (!nbvData) return t("nbv.overlay.formatNbvGuidance.no.next.view.recommendation");
  const az = Math.round(nbvData.azimuth_deg || 0);
  const el = Math.round(nbvData.elevation_deg || 0);
  const text = Number.isFinite(nbvData.expected_gain) && nbvData.expected_gain <= 0
    ? t('nbv.guidance.noGain') : nbvData.recommends_flip === true
      ? t('nbv.guidance.flip') : t('nbv.guidance.capture');
  return t("nbv.overlay.formatNbvGuidance.suggested.view.azimuth.elevation",{p1:az,p2:el,p3:text});
}

function uncertaintyToRgb(uncertainty) {
  const num = Number(uncertainty);
  if (uncertainty === null || uncertainty === undefined || !Number.isFinite(num)) {
    return [128, 128, 128]; // neutral gray for unknown/invalid (F-056)
  }
  const u = Math.max(0.0, Math.min(1.0, num));
  // Green (low uncertainty) to Yellow to Red (high uncertainty)
  let r, g, b = 0;
  if (u < 0.5) {
    r = Math.round(255 * (u * 2));
    g = 255;
  } else {
    r = 255;
    g = Math.round(255 * (2 - u * 2));
  }
  return [r, g, b];
}

function renderNbvInViewer(viewer, nbvData) {
  if (!viewer) return false;
  try {
    if (typeof viewer.setNbvOverlay === 'function') {
      viewer.setNbvOverlay(nbvData);
      return true;
    }
    if (typeof viewer.setGhostWireframe === 'function') {
      const segs = buildNbvLineSegments(nbvData);
      viewer.setGhostWireframe({ type: 'lines', params: { segments: segs } });
      return true;
    }
  } catch (e) {
    return false;
  }
  return false;
}

function clearNbvInViewer(viewer) {
  if (!viewer) return false;
  if (typeof viewer.clearNbvOverlay === 'function') {
    viewer.clearNbvOverlay();
    return true;
  }
  if (typeof viewer.clearGhostWireframe === 'function') {
    viewer.clearGhostWireframe();
    return true;
  }
  return false;
}

const nbvOverlayApi = {
  computeNbvArrowGeometry,
  buildNbvLineSegments,
  formatNbvGuidance,
  uncertaintyToRgb,
  renderNbvInViewer,
  clearNbvInViewer,
};

if (typeof module !== 'undefined' && module.exports) module.exports = nbvOverlayApi;
if (typeof window !== 'undefined') window.Scan2CADNbvOverlay = nbvOverlayApi;

})();
