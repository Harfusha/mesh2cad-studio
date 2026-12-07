type UnknownRecord = Record<string, unknown>;

export interface CandidateSummary extends UnknownRecord {
  candidate_id: string;
  source_asset_name?: string | null;
  geometry_comparison?: (UnknownRecord & { status?: string | null; same_as_candidate_id?: string | null }) | null;
  lineage?: (UnknownRecord & { source_asset_id?: string | null }) | null;
}

interface CandidateAsset { asset_id: string; original_name?: string | null }

interface CandidateListDependencies {
  api(path: string): Promise<unknown>;
  currentProjectId(): string | undefined;
  projectSelectionGeneration(): number;
  candidateSelectionGeneration(): number;
  currentCandidate(): unknown;
  currentAsset(): CandidateAsset | null;
  candidateSelect(): HTMLSelectElement;
  identity(): HTMLElement | null;
  translatedOption(render: () => string, value: string): HTMLOptionElement;
  translate(key: string, values?: Record<string, string | number>): string;
  bindText(node: Element, render: () => string): void;
  controls(): void;
}

function isRecord(value: unknown): value is UnknownRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function optionalRecord(value: unknown, label: string): UnknownRecord | null | undefined {
  if (value === undefined || value === null) return value;
  if (!isRecord(value)) throw new TypeError(`Invalid candidate ${label}.`);
  return value;
}

function optionalString(value: unknown, label: string): string | null | undefined {
  if (value === undefined || value === null || typeof value === "string") return value;
  throw new TypeError(`Invalid candidate ${label}.`);
}

function parseCandidate(value: unknown, index: number): CandidateSummary {
  if (!isRecord(value) || typeof value["candidate_id"] !== "string" || value["candidate_id"].length === 0) {
    throw new TypeError(`Invalid candidate at index ${index}.`);
  }
  const comparisonRecord = optionalRecord(value["geometry_comparison"], "geometry comparison");
  let geometryComparison: CandidateSummary["geometry_comparison"];
  if (comparisonRecord) {
    const status = optionalString(comparisonRecord["status"], "comparison status");
    const sameAsCandidateId = optionalString(comparisonRecord["same_as_candidate_id"], "comparison candidate ID");
    geometryComparison = {
      ...comparisonRecord,
      ...(status !== undefined ? { status } : {}),
      ...(sameAsCandidateId !== undefined ? { same_as_candidate_id: sameAsCandidateId } : {}),
    };
  } else {
    geometryComparison = comparisonRecord;
  }
  const lineageRecord = optionalRecord(value["lineage"], "lineage");
  const sourceAssetId = lineageRecord ? optionalString(lineageRecord["source_asset_id"], "lineage asset ID") : undefined;
  const lineage = lineageRecord ? {
    ...lineageRecord,
    ...(sourceAssetId !== undefined ? { source_asset_id: sourceAssetId } : {}),
  } : lineageRecord;
  const sourceAssetName = optionalString(value["source_asset_name"], "source asset name");
  return {
    ...value,
    candidate_id: value["candidate_id"],
    ...(sourceAssetName !== undefined ? { source_asset_name: sourceAssetName } : {}),
    ...(geometryComparison !== undefined ? { geometry_comparison: geometryComparison } : {}),
    ...(lineage !== undefined ? { lineage } : {}),
  };
}

export function parseCandidateList(value: unknown): CandidateSummary[] {
  if (!Array.isArray(value)) throw new TypeError("Candidate endpoint must return a list.");
  return value.map(parseCandidate);
}

export function createCandidateListController(deps: CandidateListDependencies) {
  let candidates: CandidateSummary[] = [];

  function updateModelIdentity(value: unknown = deps.currentCandidate()): void {
    const identity = deps.identity();
    if (!identity) return;
    if (value === null || value === undefined) {
      identity.hidden = true;
      return;
    }
    const candidate = parseCandidate(value, 0);
    const index = candidates.findIndex(item => item.candidate_id === candidate.candidate_id);
    const asset = deps.currentAsset();
    const sourceName = candidate.source_asset_name ||
      (asset && asset.asset_id === candidate.lineage?.source_asset_id ? asset.original_name : null);
    deps.bindText(identity, () => `${sourceName || deps.translate("viewer.model")} · v${index >= 0 ? index + 1 : 1}`);
    identity.hidden = false;
  }

  function render(value: unknown): CandidateSummary[] {
    candidates = parseCandidateList(value);
    const menu = deps.candidateSelect();
    const keep = menu.value;
    menu.replaceChildren(deps.translatedOption(() => deps.translate("app.clearDraft.choose.a.saved.model"), ""));
    for (const [index, candidate] of candidates.entries()) {
      const comparison = candidate.geometry_comparison;
      const previousIndex = comparison?.same_as_candidate_id
        ? candidates.findIndex(item => item.candidate_id === comparison.same_as_candidate_id) + 1 : 0;
      const label = (): string => comparison?.status === "IDENTICAL_FILE" && previousIndex > 0
        ? deps.translate("app.refreshCandidates.proposal.same.surface.as.proposal", { p1: index + 1, p2: previousIndex })
        : deps.translate("app.refreshCandidates.proposal", { p1: index + 1 });
      menu.add(deps.translatedOption(label, candidate.candidate_id));
    }
    const currentCandidate = deps.currentCandidate();
    const currentCandidateId = isRecord(currentCandidate) && typeof currentCandidate["candidate_id"] === "string"
      ? currentCandidate["candidate_id"] : undefined;
    if (currentCandidateId && candidates.some(item => item.candidate_id === currentCandidateId)) menu.value = currentCandidateId;
    else if (candidates.some(item => item.candidate_id === keep)) menu.value = keep;
    updateModelIdentity();
    deps.controls();
    return candidates;
  }

  async function refresh(): Promise<CandidateSummary[]> {
    const projectId = deps.currentProjectId();
    if (!projectId) return [];
    const projectGeneration = deps.projectSelectionGeneration();
    const candidateGeneration = deps.candidateSelectionGeneration();
    const value = await deps.api(`/projects/${projectId}/cad/candidates`);
    if (deps.currentProjectId() !== projectId || projectGeneration !== deps.projectSelectionGeneration() ||
      candidateGeneration !== deps.candidateSelectionGeneration()) return [];
    return render(value);
  }

  return { refresh, render, updateModelIdentity };
}
