import assert from "node:assert/strict";
import test from "node:test";

import { parseCleaningConfirmationResponse } from "../web/app/cleaning-confirmation-response.mts";

test("parses a valid derived-source confirmation response", () => {
  const parsed = parseCleaningConfirmationResponse({
    status: "DERIVED_SOURCE_CREATED",
    revision: 8,
    derived_asset_id: "cleaned-asset",
    removed_count: 12,
  });

  assert.deepEqual(parsed, {
    status: "DERIVED_SOURCE_CREATED",
    revision: 8,
    derived_asset_id: "cleaned-asset",
    removed_count: 12,
  });
});

test("parses candidate validation and model artifact fields", () => {
  const response = {
    status: "REVIEW_REQUIRED",
    revision: 9,
    candidate_id: "candidate-a",
    validation: { status: "VALID", brep_valid: true },
    artifacts: { "model.step": { id: "artifact-a" } },
  };

  assert.deepEqual(parseCleaningConfirmationResponse(response), response);
});

test("rejects malformed or incomplete confirmation responses", () => {
  assert.equal(parseCleaningConfirmationResponse(null), null);
  assert.equal(parseCleaningConfirmationResponse([]), null);
  assert.equal(parseCleaningConfirmationResponse({ revision: 2 }), null);
  assert.equal(parseCleaningConfirmationResponse({ status: 4 }), null);
  assert.equal(parseCleaningConfirmationResponse({ status: "OK", revision: -1 }), null);
  assert.equal(parseCleaningConfirmationResponse({ status: "OK", removed_count: 1.5 }), null);
  assert.equal(parseCleaningConfirmationResponse({ status: "DERIVED_SOURCE_CREATED", revision: 3 }), null);
  assert.equal(parseCleaningConfirmationResponse({ status: "OK", validation: [] }), null);
  assert.equal(parseCleaningConfirmationResponse({ status: "OK", artifacts: { "model.step": null } }), null);
});
