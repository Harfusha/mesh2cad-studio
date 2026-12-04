import assert from 'node:assert/strict';
import { test } from 'node:test';
import { savedPhotoAssetIds } from '../web/app/photo-annotation-assets.mts';

test('saved photo asset IDs include only linked correspondence assets once', () => {
  const annotations: unknown[] = [
    { scan_correspondences: [{ image_point: [1, 2] }], geometry_link: { asset_id: 'scan-b' } },
    { scan_correspondences: [{ image_point: [3, 4] }], geometry_link: { asset_id: 'scan-a' } },
    { scan_correspondences: [{ image_point: [5, 6] }], geometry_link: { asset_id: 'scan-b' } },
    { scan_correspondences: [], geometry_link: { asset_id: 'without-points' } },
    { scan_correspondences: [{ image_point: [7, 8] }], geometry_link: {} },
    null,
    'malformed',
  ];

  assert.deepEqual(savedPhotoAssetIds(annotations), ['scan-b', 'scan-a']);
});
