import assert from "node:assert/strict";
import test from "node:test";
import { mergeCleaningResumeResult } from "../web/cleaning-resume.mts";

test("restores a stored question only for a matching unresolved result", () => {
  const stored = {
    asset_sha256: "source-hash",
    mesh_review: { question: "Confirm the cut plane", reason: "NEEDS_PLANE" },
  };
  const current = { status: "NEEDS_CLARIFICATION", asset_sha256: "source-hash", reason: "NEEDS_PLANE" };
  assert.equal(mergeCleaningResumeResult(current, stored)["question"], "Confirm the cut plane");
  assert.equal(mergeCleaningResumeResult({ ...current, asset_sha256: "other" }, stored)["question"], undefined);
  assert.equal(mergeCleaningResumeResult({ ...current, reason: "OTHER" }, stored)["question"], undefined);
});

test("preserves current questions and rejects malformed stored text", () => {
  const stored = { question: "Stored question" };
  const current = { status: "NEEDS_CLARIFICATION", question: "Fresh question" };
  assert.equal(mergeCleaningResumeResult(current, stored)["question"], "Fresh question");
  assert.equal(mergeCleaningResumeResult({ status: "NEEDS_CLARIFICATION" }, { question: "  " })["question"], undefined);
  assert.deepEqual(mergeCleaningResumeResult(null, stored), {});
  assert.deepEqual(mergeCleaningResumeResult("bad result", null), {});
});
