import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

type Point3 = [number, number, number];
type Segment3 = [Point3, Point3];
interface FitApi {
  fitVisibleGeometryZoom(options: ViewerFitOptions): number;
}
interface Camera {
  center: Point3;
  extent: number;
  yaw: number;
  pitch: number;
  zoom: number;
  nearClip: number;
  farClip: number;
}
interface ProjectionApi {
  fitZoomForPointSets(
    pointSets: readonly (readonly Point3[])[],
    camera: Camera,
    width: number,
    height: number,
  ): number;
}
interface UnknownGeometryApi {
  boxEdges(region: unknown): Segment3[];
}
interface FitWindow {
  Scan2CADCameraProjection?: ProjectionApi;
  Scan2CADUnknownRegionGeometry?: UnknownGeometryApi;
  Scan2CADViewerFit?: FitApi;
}

function viewerFit(window: FitWindow): FitApi {
  const context = { window } as unknown as Record<string, unknown>;
  runInNewContext(readFileSync(new URL('../web/dist/viewer-fit.js', import.meta.url), 'utf8'), context);
  const api = window.Scan2CADViewerFit;
  if (!api) throw new Error('compiled viewer fit API missing');
  return api;
}

const camera: Camera = {
  center: [0, 0, 0], extent: 2, yaw: 0.2, pitch: 0.3, zoom: 1, nearClip: 0.1, farClip: 100,
};
const canvas = { clientWidth: 800, clientHeight: 600 } as HTMLCanvasElement;
const baseOptions: ViewerFitOptions = {
  layerVisibility: { scan: true, cad: true, proposal: true, uncertainty: true, unknown: true },
  points: [[1, 2, 3]], cadMeshVertices: [], cadPoints: [[4, 5, 6]], proposalPoints: [[7, 8, 9]],
  uncertaintyPoints: [[10, 11, 12]], unknownRegions: [{ id: 'unknown' }],
  observedOpenBoundaries: [{ id: 'boundary' }], camera, canvas,
};

test('fit includes visible layers and unknown geometry, with target orientation and viewport', () => {
  let captured: { pointSets: readonly (readonly Point3[])[]; camera: Camera; width: number; height: number } | undefined;
  const window = {
    Scan2CADCameraProjection: {
      fitZoomForPointSets(pointSets: readonly (readonly Point3[])[], state: Camera, width: number, height: number) {
        captured = { pointSets, camera: state, width, height };
        return 2.5;
      },
    },
    Scan2CADUnknownRegionGeometry: {
      boxEdges: (region: unknown): Segment3[] => [[
        [(region as { id: string }).id === 'unknown' ? -1 : -2, 0, 0], [1, 0, 0],
      ]],
    },
  } as unknown as FitWindow;
  const result = viewerFit(window).fitVisibleGeometryZoom({ ...baseOptions, targetYaw: 1.2, targetPitch: -0.4 });
  assert.equal(result, 2.5);
  assert.ok(captured);
  assert.deepEqual(JSON.parse(JSON.stringify(captured.pointSets)), [
    [[1, 2, 3]], [[4, 5, 6]], [[7, 8, 9]], [[10, 11, 12]], [[-1, 0, 0], [1, 0, 0]], [[-2, 0, 0], [1, 0, 0]],
  ]);
  assert.deepEqual(JSON.parse(JSON.stringify(captured.camera)), { ...camera, yaw: 1.2, pitch: -0.4 });
  assert.deepEqual([captured.width, captured.height], [800, 600]);
});

test('explicit point sets bypass layer filtering and absent projection keeps fallback zoom', () => {
  let calls = 0;
  const explicit: Point3[][] = [[[20, 0, 0]]];
  const projectedWindow = {
    Scan2CADCameraProjection: {
      fitZoomForPointSets(pointSets: readonly (readonly Point3[])[], state: Camera) {
        calls += 1;
        assert.deepEqual(JSON.parse(JSON.stringify(pointSets)), explicit);
        assert.deepEqual(JSON.parse(JSON.stringify(state)), camera);
        return 0;
      },
    },
  } as unknown as FitWindow;
  assert.equal(viewerFit(projectedWindow).fitVisibleGeometryZoom({ ...baseOptions, pointSets: explicit }), 1);
  assert.equal(calls, 1);
  const noProjectionWindow = {
    Scan2CADUnknownRegionGeometry: { boxEdges: () => [] },
  } as unknown as FitWindow;
  assert.equal(viewerFit(noProjectionWindow).fitVisibleGeometryZoom(baseOptions), 1);
});
