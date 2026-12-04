type DataRecord = Record<string, unknown>;

function asRecord(value: unknown): DataRecord | null {
  return typeof value === "object" && value !== null ? value as DataRecord : null;
}

export function isOpenSurfaceCandidate(candidate: unknown): boolean {
  const document = asRecord(candidate);
  const validation = asRecord(document?.["validation"]);
  const lineage = asRecord(document?.["lineage"]);
  const assessment = asRecord(document?.["result_assessment"] || lineage?.["result_assessment"]);

  return validation?.["status"] === "OPEN_SURFACE" ||
    validation?.["candidate_kind"] === "OPEN_SURFACE" ||
    validation?.["surface_representation"] === "OPEN_SURFACE" ||
    validation?.["solid_count"] === 0 ||
    assessment?.["geometry_status"] === "OPEN_SURFACE";
}
