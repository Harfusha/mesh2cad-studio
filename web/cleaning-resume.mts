type JsonRecord = Record<string, unknown>;

function asRecord(value: unknown): JsonRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as JsonRecord
    : {};
}

function nestedRecord(value: unknown): JsonRecord {
  return asRecord(value);
}

export function mergeCleaningResumeResult(result: unknown, storedProposal: unknown): JsonRecord {
  const current = asRecord(result);
  const stored = asRecord(storedProposal);
  const merged: JsonRecord = { ...current };
  const currentReview = nestedRecord(current["mesh_review"]);
  const storedReview = nestedRecord(stored["mesh_review"]);
  const question = stored["question"] ?? storedReview["question"];
  const currentReason = current["reason"] || current["proposal_reason"] || currentReview["reason"];
  const storedReason = stored["reason"] || stored["proposal_reason"] || storedReview["reason"];
  const sameReason = !currentReason || !storedReason || currentReason === storedReason;
  const currentHash = current["asset_sha256"] || current["source_sha256"];
  const storedHash = stored["asset_sha256"] || stored["source_sha256"];
  const sameSource = !currentHash || !storedHash || currentHash === storedHash;

  if (
    merged["status"] === "NEEDS_CLARIFICATION"
    && !merged["question"]
    && typeof question === "string"
    && question.trim().length > 0
    && sameReason
    && sameSource
  ) {
    merged["question"] = question;
  }
  return merged;
}
