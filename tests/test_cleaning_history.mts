import assert from "node:assert/strict";
import test from "node:test";
import { createAssetStateStore, createCleaningRegionState, createHistory } from "../web/app/cleaning-history.mts";

interface RegionState {
  remove: { center: [number, number, number]; radius: number }[];
  keep: { center: [number, number, number]; radius: number }[];
}
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

test("undo stores independent snapshots and isolates asset histories", () => {
  const history = createHistory(2);
  const state: RegionState = { remove: [], keep: [] };
  history.push(state, "raw-asset");
  state.remove.push({ center: [1, 2, 3], radius: 4 });
  history.push(state, "raw-asset");
  state.keep.push({ center: [4, 5, 6], radius: 2 });
  assert.deepEqual(normalize(history.undo("raw-asset")), { remove: [{ center: [1, 2, 3], radius: 4 }], keep: [] });
  assert.equal(history.canUndo("other-asset"), false);
  assert.equal(history.undo("other-asset"), null);
  assert.deepEqual(normalize(history.undo("raw-asset")), { remove: [], keep: [] });
  history.push(state, "raw-asset");
  history.push(state, "raw-asset");
  history.push(state, "raw-asset");
  assert.equal(history.canUndo("raw-asset"), true);
  assert.deepEqual(normalize(history.undo("raw-asset")), normalize(state));
});

test("bounds interleaved histories per asset", () => {
  const history = createHistory(3);
  const assetA: RegionState = { remove: [{ center: [1, 0, 0], radius: 1 }], keep: [] };
  const assetB: RegionState = { remove: [], keep: [{ center: [0, 1, 0], radius: 2 }] };
  history.push({ remove: [], keep: [] }, "asset-a");
  history.push(assetA, "asset-a");
  history.push({ remove: [], keep: [] }, "asset-b");
  history.push(assetB, "asset-b");
  assert.equal(history.canUndo("asset-a"), true);
  assert.equal(history.canUndo("asset-b"), true);
  assert.deepEqual(normalize(history.undo("asset-a")), normalize(assetA));
  assert.deepEqual(normalize(history.undo("asset-b")), normalize(assetB));
  const bounded = createHistory(2);
  bounded.push(assetA, "asset-a");
  bounded.push(assetB, "asset-b");
  bounded.push(assetB, "asset-b");
  assert.equal(bounded.canUndo("asset-a"), false);
});

test("state store clones snapshots, refreshes LRU order, and evicts old assets", () => {
  const states = createAssetStateStore();
  const assetA: RegionState = { remove: [{ center: [1, 0, 0], radius: 1 }], keep: [] };
  const assetB: RegionState = { remove: [], keep: [{ center: [0, 1, 0], radius: 2 }] };
  states.save("asset-a", assetA);
  states.save("asset-b", assetB);
  assetA.remove[0]!.center[0] = 99;
  assert.deepEqual(normalize(states.load("asset-a")), { remove: [{ center: [1, 0, 0], radius: 1 }], keep: [] });
  assert.deepEqual(normalize(states.load("asset-b")), normalize(assetB));
  const loadedB = states.load("asset-b");
  loadedB.keep[0]!.center[1] = 99;
  assert.deepEqual(normalize(states.load("asset-b")), normalize(assetB));
  const bounded = createAssetStateStore(2);
  bounded.save("asset-a", assetA);
  bounded.save("asset-b", assetB);
  bounded.load("asset-a");
  bounded.save("asset-c", { remove: [], keep: [] });
  assert.deepEqual(normalize(bounded.load("asset-b")), { remove: [], keep: [] });
  assert.deepEqual(normalize(bounded.load("asset-a")), normalize(assetA));
});

test("rejects invalid history capacities", () => {
  assert.throws(() => createHistory(0), /INVALID_HISTORY_LIMIT/);
  assert.throws(() => createAssetStateStore(Number.POSITIVE_INFINITY), /INVALID_HISTORY_LIMIT/);
});

test("cleaning region state saves per asset, restores after switching, and undoes current asset", () => {
  const regions = createCleaningRegionState(2);
  regions.switchAsset("asset-a");
  regions.state.remove.push({ center: [1, 2, 3], radius: 4 });
  regions.remember("asset-a");
  regions.state.keep.push({ center: [4, 5, 6], radius: 2 });

  regions.switchAsset("asset-b");
  assert.deepEqual(normalize(regions.state), { remove: [], keep: [] });
  regions.state.remove.push({ center: [7, 8, 9], radius: 1 });
  regions.remember("asset-b");
  regions.switchAsset("asset-a");
  assert.deepEqual(normalize(regions.state), {
    remove: [{ center: [1, 2, 3], radius: 4 }],
    keep: [{ center: [4, 5, 6], radius: 2 }],
  });

  assert.equal(regions.undo("asset-a"), true);
  assert.deepEqual(normalize(regions.state), {
    remove: [{ center: [1, 2, 3], radius: 4 }],
    keep: [],
  });
  assert.equal(regions.canUndo("asset-b"), true);
  regions.clear();
  assert.deepEqual(normalize(regions.state), { remove: [], keep: [] });
  assert.equal(regions.canUndo("asset-b"), false);
});
