import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

type Point3 = [number, number, number];
type ProjectedPoint = [number, number, number];
type Triangle3 = [Point3, Point3, Point3];

interface Camera {
  center: Point3;
  extent: number;
  yaw: number;
  pitch: number;
  zoom: number;
  nearClip: number;
  farClip: number;
}

interface CameraProjectionApi {
  createCamera(options?: Partial<Camera>): Camera;
  getViewportAspect(width: number, height: number): number;
  fitZoomForPointSets(pointSets: readonly (readonly Point3[])[], camera: Camera, width: number, height: number): number;
  transformWorldToView(point: Point3, camera: Camera): { x: number; y: number; z: number; distance: number; denom: number };
  projectPointToScreen(point: Point3, camera: Camera, width: number, height: number): ProjectedPoint;
  createProjector(camera: Camera, width: number, height: number): (point: Point3) => ProjectedPoint;
  unprojectScreenRay(screenX: number, screenY: number, camera: Camera, width: number, height: number): { origin: Point3; direction: Point3; focalDistance: number };
  circleScreenAspectRatio(center: Point3, radius: number, camera: Camera, width: number, height: number): number;
}

interface PickingApi {
  pickProjectedPoint(points: Point3[], project: (point: Point3) => ProjectedPoint, x: number, y: number, radius: number): Point3 | null;
  pickProjectedTriangles(triangles: Triangle3[], project: (point: Point3) => ProjectedPoint, x: number, y: number): { face_index: number } | null;
}

function cameraApi(): CameraProjectionApi {
  const script = readFileSync(new URL('../web/dist/camera-projection.js', import.meta.url), 'utf8');
  const browserWindow = {} as Window;
  const sandbox: Record<string, unknown> = { window: browserWindow };
  runInNewContext(script, sandbox);
  const value = browserWindow.Scan2CADCameraProjection;
  if (!value) throw new Error('compiled camera projection API missing');
  return value as CameraProjectionApi;
}

const pickingSandbox: Record<string, unknown> = {};
runInNewContext(readFileSync(new URL('../web/dist/viewer-picking.js', import.meta.url), 'utf8'), pickingSandbox);
const picking = pickingSandbox["Scan2CADViewerPicking"] as PickingApi | undefined;
if (!picking) throw new Error('compiled viewer picking API missing');
const projection = cameraApi();
const standardCamera = projection.createCamera({
  center: [0, 0, 0],
  extent: 2,
  yaw: 0,
  pitch: 0,
  zoom: 1,
  nearClip: 0.1,
  farClip: 100,
});

test('projects circles consistently across viewport shapes, pixel ratios and zooms', () => {
  const viewports = [
    { width: 960, height: 330, name: 'wide 960x330' },
    { width: 1920, height: 1080, name: '1080p 1920x1080' },
    { width: 500, height: 800, name: 'portrait 500x800' },
    { width: 1000, height: 1000, name: 'square 1000x1000' },
  ];
  for (const viewport of viewports) {
    for (const zoom of [0.2, 1, 6]) {
      const camera = projection.createCamera({ center: [0, 0, 0], extent: 2, yaw: 0, pitch: 0, zoom });
      const ratio = projection.circleScreenAspectRatio([0, 0, 0], 0.5, camera, viewport.width, viewport.height);
      assert.ok(Number.isFinite(ratio), `ratio must be finite for ${viewport.name} at zoom ${zoom}`);
      assert.ok(ratio >= 0.99 && ratio <= 1.01, `ratio ${ratio} outside tolerance for ${viewport.name} at zoom ${zoom}`);
    }
  }
});

test('fit frames visible point sets at portrait, desktop and ultrawide viewports without clipping', () => {
  const points: Point3[] = [[-1,-0.5,-0.1],[-1,-0.5,0.1],[-1,0.5,-0.1],[-1,0.5,0.1],[1,-0.5,-0.1],[1,-0.5,0.1],[1,0.5,-0.1],[1,0.5,0.1]];
  for (const [width,height] of [[390,500],[768,600],[1366,768],[1920,550]] as const) {
    for (const [yaw,pitch] of [[0,0],[0.65,0.38],[1.57,0],[0,1.55]] as const) {
      const camera=projection.createCamera({extent:2,yaw,pitch});
      camera.zoom=projection.fitZoomForPointSets([points.slice(0,4),points.slice(4)],camera,width,height);
      const projected=points.map(point=>projection.projectPointToScreen(point,camera,width,height));
      for (const [x,y] of projected) {
        assert.ok(Number.isFinite(x)&&Number.isFinite(y));
        assert.ok(x>=width*0.115&&x<=width*0.885, String(x));
        assert.ok(y>=height*0.115&&y<=height*0.885, String(y));
      }
      const occupiedWidth=(Math.max(...projected.map(p=>p[0]))-Math.min(...projected.map(p=>p[0])))/width;
      const occupiedHeight=(Math.max(...projected.map(p=>p[1]))-Math.min(...projected.map(p=>p[1])))/height;
      assert.ok(Math.max(occupiedWidth,occupiedHeight)>0.48);
    }
  }
  assert.equal(projection.fitZoomForPointSets([],standardCamera,960,330),1);
  assert.equal(projection.fitZoomForPointSets([points],standardCamera,0,330),1);
});

test('clips points behind the camera and outside near/far planes', () => {
  const behind = projection.projectPointToScreen([0, 0, 10], standardCamera, 960, 330);
  const near = projection.projectPointToScreen([0, 0, 3.35], standardCamera, 960, 330);
  assert.ok(Number.isNaN(behind[0]) || behind[2] < 0);
  assert.ok(Number.isNaN(near[0]) || near[2] < 0);

  const visible = projection.projectPointToScreen([0, 0, 0], standardCamera, 960, 330);
  assert.ok(Number.isFinite(visible[0]) && Number.isFinite(visible[1]) && visible[2] > 0);
  assert.equal(Math.round(visible[0]), 480);
  assert.equal(Math.round(visible[1]), 165);
});

test('point picking rejects clipped samples', () => {
  const front: Point3 = [0, 0, 0];
  const behind: Point3 = [0, 0, 10];
  const near: Point3 = [0, 0, 3.35];
  const project = (point: Point3): ProjectedPoint => projection.projectPointToScreen(point, standardCamera, 960, 330);
  assert.deepEqual(picking.pickProjectedPoint([front, behind, near], project, 480, 165, 12), front);
  assert.equal(picking.pickProjectedPoint([behind, near], project, 480, 165, 50), null);
});

test('screen rays reproject within two pixels', () => {
  for (const [screenX, screenY] of [[480, 165], [100, 50], [800, 280], [300, 200]] as const) {
    const ray = projection.unprojectScreenRay(screenX, screenY, standardCamera, 960, 330);
    assert.ok(ray.direction.every(Number.isFinite));
    const point: Point3 = [
      ray.origin[0] + ray.direction[0] * ray.focalDistance,
      ray.origin[1] + ray.direction[1] * ray.focalDistance,
      ray.origin[2] + ray.direction[2] * ray.focalDistance,
    ];
    const projected = projection.projectPointToScreen(point, standardCamera, 960, 330);
    const pixelError = Math.hypot(projected[0] - screenX, projected[1] - screenY);
    assert.ok(pixelError <= 2, `ray error ${pixelError}px at (${screenX}, ${screenY})`);
  }
});

test('triangle picking selects the front triangle and rejects clipped geometry', () => {
  const front: Triangle3 = [[-0.5, -0.5, 0], [0.5, -0.5, 0], [0, 0.5, 0]];
  const behind: Triangle3 = [[-0.5, -0.5, 10], [0.5, -0.5, 10], [0, 0.5, 10]];
  const project = (point: Point3): ProjectedPoint => projection.projectPointToScreen(point, standardCamera, 960, 330);
  assert.equal(picking.pickProjectedTriangles([behind, front], project, 480, 165)?.face_index, 1);
  assert.equal(picking.pickProjectedTriangles([behind], project, 480, 165), null);
});
