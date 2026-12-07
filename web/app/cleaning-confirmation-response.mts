export interface CleaningConfirmationResponse extends Record<string, unknown> {
  status: string;
  revision?: number;
  reason?: string;
  derived_asset_id?: string;
  removed_count?: number;
  candidate_id?: string;
  validation?: Record<string, unknown>;
  artifacts?: Record<string, unknown> & {
    "model.step"?: { id?: string; [key: string]: unknown };
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export function parseCleaningConfirmationResponse(value: unknown): CleaningConfirmationResponse | null {
  if (!isRecord(value) || typeof value["status"] !== "string" || value["status"].length === 0) return null;

  const revision = value["revision"];
  if (revision !== undefined && (!Number.isSafeInteger(revision) || (revision as number) < 0)) return null;

  for (const key of ["reason", "derived_asset_id", "candidate_id"] as const) {
    const field = value[key];
    if (field !== undefined && typeof field !== "string") return null;
  }

  const removedCount = value["removed_count"];
  if (removedCount !== undefined && (!Number.isSafeInteger(removedCount) || (removedCount as number) < 0)) return null;

  if (value["status"] === "DERIVED_SOURCE_CREATED" &&
      (typeof value["derived_asset_id"] !== "string" || value["derived_asset_id"].length === 0 ||
       !Number.isSafeInteger(removedCount) || typeof revision !== "number")) return null;

  const validation = value["validation"];
  if (validation !== undefined && !isRecord(validation)) return null;

  const artifacts = value["artifacts"];
  if (artifacts !== undefined && !isRecord(artifacts)) return null;
  if (isRecord(artifacts)) {
    const step = artifacts["model.step"];
    if (step !== undefined && !isRecord(step)) return null;
    if (isRecord(step) && step["id"] !== undefined && typeof step["id"] !== "string") return null;
  }

  return value as CleaningConfirmationResponse;
}
