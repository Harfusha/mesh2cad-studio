import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

interface CleaningSourceApi {
  isOriginalRawAsset(asset: unknown): boolean;
}

const context = {} as vm.Context & { Scan2CadCleaningSource?: CleaningSourceApi };
context["globalThis"] = context;
context["window"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/cleaning-source.js"), "utf8"), context);
const api = context.Scan2CadCleaningSource;
assert.ok(api);

test("recognizes only nonempty raw scan assets", () => {
  assert.equal(api.isOriginalRawAsset({ asset_id: "scan-1", source_kind: "SCAN" }), true);
  assert.equal(api.isOriginalRawAsset({ asset_id: "cad-1", source_kind: "DERIVED_CAD" }), false);
  assert.equal(api.isOriginalRawAsset({ asset_id: "", source_kind: "SCAN" }), false);
  assert.equal(api.isOriginalRawAsset({ source_kind: "SCAN" }), false);
  assert.equal(api.isOriginalRawAsset(null), false);
  assert.equal(api.isOriginalRawAsset("scan-1"), false);
});
