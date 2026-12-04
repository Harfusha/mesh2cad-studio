import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

interface RegionState {
  remove: { center: [number, number, number]; radius: number }[];
  keep: { center: [number, number, number]; radius: number }[];
}
interface HistoryApi {
  push(regions: RegionState, assetId: string): void;
  undo(assetId: string): RegionState | null;
  canUndo(assetId: string): boolean;
  clearAsset(assetId: string): void;
  clear(): void;
}
interface StateStoreApi {
  save(assetId: string, regions: RegionState): void;
  load(assetId: string): RegionState;
  push(regions: RegionState, assetId: string): void;
  undo(assetId: string): RegionState | null;
  canUndo(assetId: string): boolean;
  clear(): void;
}
interface HistoryModule {
  createHistory(limit?: number): HistoryApi;
  createAssetStateStore(limit?: number): StateStoreApi;
}

const context = {} as vm.Context & { Scan2CADCleaningHistory?: HistoryModule };
context["globalThis"] = context;
context["window"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/cleaning-history.js"), "utf8"), context);
const module = context.Scan2CADCleaningHistory;
assert.ok(module);
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

test("undo stores independent snapshots and isolates asset histories", () => {
  const history = module.createHistory(2);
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
  const history = module.createHistory(3);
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
  const bounded = module.createHistory(2);
  bounded.push(assetA, "asset-a");
  bounded.push(assetB, "asset-b");
  bounded.push(assetB, "asset-b");
  assert.equal(bounded.canUndo("asset-a"), false);
});

test("state store clones snapshots, refreshes LRU order, and evicts old assets", () => {
  const states = module.createAssetStateStore();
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
  const bounded = module.createAssetStateStore(2);
  bounded.save("asset-a", assetA);
  bounded.save("asset-b", assetB);
  bounded.load("asset-a");
  bounded.save("asset-c", { remove: [], keep: [] });
  assert.deepEqual(normalize(bounded.load("asset-b")), { remove: [], keep: [] });
  assert.deepEqual(normalize(bounded.load("asset-a")), normalize(assetA));
});

test("rejects invalid history capacities", () => {
  assert.throws(() => module.createHistory(0), /INVALID_HISTORY_LIMIT/);
  assert.throws(() => module.createAssetStateStore(Number.POSITIVE_INFINITY), /INVALID_HISTORY_LIMIT/);
});
