import assert from "node:assert/strict";
import test from "node:test";
import { isOriginalRawAsset } from "../web/app/cleaning-source.mts";

test("recognizes only nonempty raw scan assets", () => {
  assert.equal(isOriginalRawAsset({ asset_id: "scan-1", source_kind: "SCAN" }), true);
  assert.equal(isOriginalRawAsset({ asset_id: "cad-1", source_kind: "DERIVED_CAD" }), false);
  assert.equal(isOriginalRawAsset({ asset_id: "", source_kind: "SCAN" }), false);
  assert.equal(isOriginalRawAsset({ source_kind: "SCAN" }), false);
  assert.equal(isOriginalRawAsset(null), false);
  assert.equal(isOriginalRawAsset("scan-1"), false);
});
