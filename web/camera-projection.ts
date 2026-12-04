(() => {
type Point3 = [number, number, number];
type ProjectedPoint = [number, number, number];

interface Camera {
  center: Point3;
  extent: number;
  yaw: number;
  pitch: number;
  zoom: number;
  nearClip: number;
  farClip: number;
}

interface CameraBasis {
  sy: number;
  cy: number;
  sp: number;
  cp: number;
}

interface ViewPoint {
  x: number;
  y: number;
  z: number;
  distance: number;
  denom: number;
}

interface ScreenRay {
  origin: Point3;
  direction: Point3;
  focalDistance: number;
}

function createCamera(options: Partial<Camera> = {}): Camera {
  return {
    center: options.center ? [...options.center] : [0, 0, 0],
    extent: Number.isFinite(options.extent) && (options.extent ?? 0) > 0 ? options.extent ?? 1 : 1,
    yaw: Number.isFinite(options.yaw) ? options.yaw ?? 0.65 : 0.65,
    pitch: Number.isFinite(options.pitch) ? options.pitch ?? 0.38 : 0.38,
    zoom: Number.isFinite(options.zoom) && (options.zoom ?? 0) > 0 ? options.zoom ?? 1 : 1,
    nearClip: Number.isFinite(options.nearClip) ? options.nearClip ?? 0.1 : 0.1,
    farClip: Number.isFinite(options.farClip) ? options.farClip ?? 100 : 100,
  };
}

function getViewportAspect(width: number, height: number): number {
  if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) return 1;
  return width / height;
}

function cameraBasis(camera: Camera): CameraBasis {
  return {
    sy: Math.sin(camera.yaw),
    cy: Math.cos(camera.yaw),
    sp: Math.sin(camera.pitch),
    cp: Math.cos(camera.pitch),
  };
}

function transformWorldToViewWithBasis(
  point: Point3,
  camera: Camera,
  { sy, cy, sp, cp }: CameraBasis,
  view: ViewPoint = { x: 0, y: 0, z: 0, distance: 0, denom: 0 },
): ViewPoint {
  const a = (point[0] - camera.center[0]) * 2 / camera.extent;
  const b = (point[1] - camera.center[1]) * 2 / camera.extent;
  const c = (point[2] - camera.center[2]) * 2 / camera.extent;
  const x = cy * a + sy * c;
  const z = -sy * a + cy * c;
  const y = cp * b - sp * z;
  const zz = sp * b + cp * z;
  const distance = 3.4 / camera.zoom;
  const denom = distance - zz;
  view.x = x;
  view.y = y;
  view.z = zz;
  view.distance = distance;
  view.denom = denom;
  return view;
}

function transformWorldToView(point: Point3, camera: Camera): ViewPoint {
  return transformWorldToViewWithBasis(point, camera, cameraBasis(camera));
}

/** Frame the visible geometry with a 12% screen margin on every side.
 *  In view coordinates, the perspective denominator is distance - z.
 *  Solve the x/y screen limit and near-plane constraints for that distance. */
function fitZoomForPointSets(pointSets: readonly (readonly Point3[])[], camera: Camera, width: number, height: number): number {
  if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) return 1;
  const aspect = getViewportAspect(width, height);
  const halfCoverage = 0.38;
  const basis = cameraBasis(camera);
  const view: ViewPoint = { x: 0, y: 0, z: 0, distance: 0, denom: 0 };
  const near = Math.max(0.1, Number.isFinite(camera.nearClip) ? camera.nearClip : 0.1);
  let requiredDistance = 0;
  let geometryCount = 0;
  for (const points of pointSets) {
    for (const point of points) {
      const { x, y, z } = transformWorldToViewWithBasis(point, camera, basis, view);
      if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) continue;
      geometryCount += 1;
      requiredDistance = Math.max(requiredDistance, z + Math.max(near + 0.05, Math.abs(x) / (aspect * halfCoverage), Math.abs(y) / halfCoverage));
    }
  }
  if (!geometryCount) return 1;
  return Math.max(0.2, Math.min(6, 3.4 / Math.max(requiredDistance, 0.57)));
}

function projectPointToScreen(point: Point3, camera: Camera, width: number, height: number): ProjectedPoint {
  const view = transformWorldToView(point, camera);
  const near = Number.isFinite(camera.nearClip) ? camera.nearClip : 0.1;
  const far = Number.isFinite(camera.farClip) ? camera.farClip : 100;
  if (view.denom < near || view.denom > far) return [Number.NaN, Number.NaN, -1];
  const aspect = getViewportAspect(width, height);
  return [
    (view.x / (view.denom * aspect) + 0.5) * width,
    (0.5 - view.y / view.denom) * height,
    view.denom,
  ];
}

function createProjector(camera: Camera, width: number, height: number): (point: Point3) => ProjectedPoint {
  const aspect = getViewportAspect(width, height);
  const basis = cameraBasis(camera);
  const view: ViewPoint = { x: 0, y: 0, z: 0, distance: 0, denom: 0 };
  const near = Number.isFinite(camera.nearClip) ? camera.nearClip : 0.1;
  const far = Number.isFinite(camera.farClip) ? camera.farClip : 100;
  return (point) => {
    const projected = transformWorldToViewWithBasis(point, camera, basis, view);
    if (projected.denom < near || projected.denom > far) return [Number.NaN, Number.NaN, -1];
    return [
      (projected.x / (projected.denom * aspect) + 0.5) * width,
      (0.5 - projected.y / projected.denom) * height,
      projected.denom,
    ];
  };
}

function unprojectScreenRay(screenX: number, screenY: number, camera: Camera, width: number, height: number): ScreenRay {
  const aspect = getViewportAspect(width, height);
  const distance = 3.4 / camera.zoom;
  const vx = (screenX / width - 0.5) * aspect * distance;
  const vy = (0.5 - screenY / height) * distance;
  const vz = -distance;
  const sp = Math.sin(camera.pitch);
  const cp = Math.cos(camera.pitch);
  const sy = Math.sin(camera.yaw);
  const cy = Math.cos(camera.yaw);
  const ry = cp * vy + sp * vz;
  const rz = -sp * vy + cp * vz;
  const rx = cy * vx - sy * rz;
  const rzz = sy * vx + cy * rz;
  const dirLen = Math.hypot(rx, ry, rzz);
  const direction: Point3 = dirLen > 1e-9 ? [rx / dirLen, ry / dirLen, rzz / dirLen] : [0, 0, -1];
  const ey = sp * distance;
  const ez = cp * distance;
  const ex = -sy * ez;
  const ezz = cy * ez;
  const eyeWorld: Point3 = [
    camera.center[0] + ex * (camera.extent / 2),
    camera.center[1] + ey * (camera.extent / 2),
    camera.center[2] + ezz * (camera.extent / 2),
  ];
  return { origin: eyeWorld, direction, focalDistance: (distance * camera.extent) / 2 };
}

function circleScreenAspectRatio(centerPoint: Point3, radius: number, camera: Camera, width: number, height: number): number {
  const rightPoint: Point3 = [centerPoint[0] + radius, centerPoint[1], centerPoint[2]];
  const topPoint: Point3 = [centerPoint[0], centerPoint[1] + radius, centerPoint[2]];
  const centerProj = projectPointToScreen(centerPoint, camera, width, height);
  const rightProj = projectPointToScreen(rightPoint, camera, width, height);
  const topProj = projectPointToScreen(topPoint, camera, width, height);
  if (!Number.isFinite(centerProj[0]) || !Number.isFinite(rightProj[0]) || !Number.isFinite(topProj[0])) return Number.NaN;
  const pixelRadiusX = Math.abs(rightProj[0] - centerProj[0]);
  const pixelRadiusY = Math.abs(topProj[1] - centerProj[1]);
  return pixelRadiusY > 1e-6 ? pixelRadiusX / pixelRadiusY : Number.NaN;
}

const api = {
  createCamera,
  getViewportAspect,
  fitZoomForPointSets,
  transformWorldToView,
  projectPointToScreen,
  createProjector,
  unprojectScreenRay,
  circleScreenAspectRatio,
};
if (typeof window !== 'undefined') window.Scan2CADCameraProjection = api;
})();
