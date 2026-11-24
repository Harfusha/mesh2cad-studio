'use strict';

/**
 * 3D Next Best View (NBV) visualization and uncertainty heatmap utilities (§4.2 A-14).
 */

function computeNbvArrowGeometry(nbvData) {
  if (!nbvData || !Array.isArray(nbvData.position) || !Array.isArray(nbvData.look_at)) {
    throw new Error('Neplatná data pro Next Best View');
  }

  const [px, py, pz] = nbvData.position;
  const [lx, ly, lz] = nbvData.look_at;

  const dx = lx - px;
  const dy = ly - py;
  const dz = lz - pz;
  const length = Math.sqrt(dx * dx + dy * dy + dz * dz);

  if (length < 1e-4) {
    throw new Error('Příliš krátký vektor pohledu');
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

function formatNbvGuidance(nbvData) {
  if (!nbvData) return 'Žádné doporučení nového pohledu.';
  const az = Math.round(nbvData.azimuth_deg || 0);
  const el = Math.round(nbvData.elevation_deg || 0);
  const text = nbvData.hud_guidance_text || '';
  return `Doporučený pohled: Azimut ${az}°, Elevace ${el}° — ${text}`;
}

function uncertaintyToRgb(uncertainty) {
  const u = Math.max(0.0, Math.min(1.0, Number(uncertainty) || 0.0));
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

const nbvOverlayApi = {
  computeNbvArrowGeometry,
  formatNbvGuidance,
  uncertaintyToRgb,
};

if (typeof module !== 'undefined' && module.exports) module.exports = nbvOverlayApi;
if (typeof window !== 'undefined') window.Scan2CADNbvOverlay = nbvOverlayApi;
