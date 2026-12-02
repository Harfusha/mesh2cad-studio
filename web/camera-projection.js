(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Scan2CADCameraProjection = api;
})(typeof globalThis !== 'undefined' ? globalThis : null, function () {
  'use strict';

  function createCamera(options = {}) {
    return {
      center: options.center ? [...options.center] : [0, 0, 0],
      extent: Number.isFinite(options.extent) && options.extent > 0 ? options.extent : 1.0,
      yaw: Number.isFinite(options.yaw) ? options.yaw : 0.65,
      pitch: Number.isFinite(options.pitch) ? options.pitch : 0.38,
      zoom: Number.isFinite(options.zoom) && options.zoom > 0 ? options.zoom : 1.0,
      nearClip: Number.isFinite(options.nearClip) ? options.nearClip : 0.1,
      farClip: Number.isFinite(options.farClip) ? options.farClip : 100.0,
    };
  }

  function getViewportAspect(width, height) {
    if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) return 1.0;
    return width / height;
  }

  function cameraBasis(camera) {
    return { sy: Math.sin(camera.yaw), cy: Math.cos(camera.yaw),
      sp: Math.sin(camera.pitch), cp: Math.cos(camera.pitch) };
  }

  function transformWorldToViewWithBasis(point, camera, { sy, cy, sp, cp }, view = {}) {
    const a = (point[0] - camera.center[0]) * 2 / camera.extent;
    const b = (point[1] - camera.center[1]) * 2 / camera.extent;
    const c = (point[2] - camera.center[2]) * 2 / camera.extent;
    const x = cy * a + sy * c;
    const z = -sy * a + cy * c;
    const y = cp * b - sp * z;
    const zz = sp * b + cp * z;
    const distance = 3.4 / camera.zoom;
    const denom = distance - zz;
    view.x = x; view.y = y; view.z = zz; view.distance = distance; view.denom = denom;
    return view;
  }

  function transformWorldToView(point, camera) {
    return transformWorldToViewWithBasis(point, camera, cameraBasis(camera));
  }

  function projectPointToScreen(point, camera, width, height) {
    const view = transformWorldToView(point, camera);
    const near = Number.isFinite(camera.nearClip) ? camera.nearClip : 0.1;
    const far = Number.isFinite(camera.farClip) ? camera.farClip : 100.0;
    if (view.denom < near || view.denom > far) {
      return [NaN, NaN, -1];
    }
    const aspect = getViewportAspect(width, height);
    const screenX = (view.x / (view.denom * aspect) + 0.5) * width;
    const screenY = (0.5 - view.y / view.denom) * height;
    return [screenX, screenY, view.denom];
  }

  function createProjector(camera, width, height) {
    const aspect = getViewportAspect(width, height);
    const basis = cameraBasis(camera), view = {};
    const near = Number.isFinite(camera.nearClip) ? camera.nearClip : 0.1;
    const far = Number.isFinite(camera.farClip) ? camera.farClip : 100.0;
    return point => {
      const projected = transformWorldToViewWithBasis(point, camera, basis, view);
      if (projected.denom < near || projected.denom > far) return [NaN, NaN, -1];
      return [(projected.x / (projected.denom * aspect) + 0.5) * width,
        (0.5 - projected.y / projected.denom) * height, projected.denom];
    };
  }

  function unprojectScreenRay(screenX, screenY, camera, width, height) {
    const aspect = getViewportAspect(width, height);
    const distance = 3.4 / camera.zoom;
    const vx = (screenX / width - 0.5) * aspect * distance;
    const vy = (0.5 - screenY / height) * distance;
    const vz = -distance;

    const sp = Math.sin(camera.pitch), cp = Math.cos(camera.pitch);
    const sy = Math.sin(camera.yaw), cy = Math.cos(camera.yaw);

    const ry = cp * vy + sp * vz;
    const rz = -sp * vy + cp * vz;
    const rx = cy * vx - sy * rz;
    const rzz = sy * vx + cy * rz;
    const dirLen = Math.hypot(rx, ry, rzz);
    const direction = dirLen > 1e-9 ? [rx / dirLen, ry / dirLen, rzz / dirLen] : [0, 0, -1];

    const ey = sp * distance;
    const ez = cp * distance;
    const ex = -sy * ez;
    const ezz = cy * ez;
    const eyeWorld = [
      camera.center[0] + ex * (camera.extent / 2),
      camera.center[1] + ey * (camera.extent / 2),
      camera.center[2] + ezz * (camera.extent / 2),
    ];

    return {
      origin: eyeWorld,
      direction,
      focalDistance: (distance * camera.extent) / 2,
    };
  }

  function circleScreenAspectRatio(centerPoint, radius, camera, width, height) {
    const rightPoint = [centerPoint[0] + radius, centerPoint[1], centerPoint[2]];
    const topPoint = [centerPoint[0], centerPoint[1] + radius, centerPoint[2]];
    const centerProj = projectPointToScreen(centerPoint, camera, width, height);
    const rightProj = projectPointToScreen(rightPoint, camera, width, height);
    const topProj = projectPointToScreen(topPoint, camera, width, height);
    if (!Number.isFinite(centerProj[0]) || !Number.isFinite(rightProj[0]) || !Number.isFinite(topProj[0])) {
      return NaN;
    }
    const pixelRadiusX = Math.abs(rightProj[0] - centerProj[0]);
    const pixelRadiusY = Math.abs(topProj[1] - centerProj[1]);
    return pixelRadiusY > 1e-6 ? pixelRadiusX / pixelRadiusY : NaN;
  }

  return {
    createCamera,
    getViewportAspect,
    transformWorldToView,
    projectPointToScreen,
    createProjector,
    unprojectScreenRay,
    circleScreenAspectRatio,
  };
});
