import type { CandidateResultDocument } from "./candidate-result.mjs";

export type CopilotCandidate = CandidateResultDocument;

export interface CopilotResponse {
  action: string;
  proposal_id?: string;
  proposal_revision?: number;
  revision?: number;
  reply?: string;
  candidate_id?: string;
  artifacts?: unknown;
  validation?: { volume_mm3?: number | null };
}

export interface CopilotResponseDependencies {
  projectId: string;
  revision(): number;
  current(): boolean;
  currentCandidate(): CopilotCandidate | null;
  setCandidate(candidate: CopilotCandidate): void;
  readCandidateForReview(projectId: string, candidateId: string): Promise<CandidateResultDocument>;
  api(path: string): Promise<unknown>;
  updateRevision(revision: unknown): void;
  showChangePreview(preview: unknown, message: string): void;
  loadModelPreview(projectId: string, candidateId: string, current: () => boolean): Promise<void>;
  renderWizardDownloads(value: { candidate_id: string; artifacts?: unknown }): void;
  setVolume(volume: number): void;
  refreshCandidates(): Promise<unknown>;
  setSelectedCandidateId(candidateId: string): void;
  report(key: string): void;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function optionalNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function hasCandidate(value: unknown, candidateId: string): boolean {
  return Array.isArray(value) && value.some(candidate => isRecord(candidate) && candidate["candidate_id"] === candidateId);
}

export function parseCopilotResponse(value: unknown): CopilotResponse {
  if (!isRecord(value) || typeof value["action"] !== "string") {
    throw new TypeError("Copilot returned an invalid response.");
  }
  const validation = value["validation"];
  const volume = isRecord(validation) ? optionalNumber(validation["volume_mm3"]) : undefined;
  const proposalRevision = optionalNumber(value["proposal_revision"]);
  const revision = optionalNumber(value["revision"]);
  return {
    action: value["action"],
    ...(typeof value["proposal_id"] === "string" ? { proposal_id: value["proposal_id"] } : {}),
    ...(proposalRevision !== undefined ? { proposal_revision: proposalRevision } : {}),
    ...(revision !== undefined ? { revision } : {}),
    ...(typeof value["candidate_id"] === "string" ? { candidate_id: value["candidate_id"] } : {}),
    ...(typeof value["reply"] === "string" ? { reply: value["reply"] } : {}),
    ...(Object.hasOwn(value, "artifacts") ? { artifacts: value["artifacts"] } : {}),
    ...(isRecord(validation) ? { validation: volume !== undefined ? { volume_mm3: volume } : {} } : {}),
  };
}

export async function applyCopilotResponse(
  response: CopilotResponse,
  message: string,
  dependencies: CopilotResponseDependencies,
): Promise<void> {
  if (!dependencies.current()) return;

  if (response.action === "PROPOSAL") {
    if (!response.proposal_id) throw new TypeError("Copilot proposal is missing its ID.");
    dependencies.updateRevision(response.proposal_revision ?? response.revision);
    const preview = await dependencies.api(
      `/projects/${dependencies.projectId}/candidate-changes/${response.proposal_id}?expected_revision=${encodeURIComponent(dependencies.revision())}`,
    );
    if (!dependencies.current()) return;
    dependencies.showChangePreview(preview, message);
    dependencies.report("app.sendCopilotMessage.change.proposal.ready.for.review.a.candidate.is");
    return;
  }

  if (response.action === "MODEL_UPDATED") {
    if (!response.candidate_id) throw new TypeError("Updated Copilot model is missing its candidate ID.");
    dependencies.updateRevision(response.revision);
    const candidate = await dependencies.readCandidateForReview(dependencies.projectId, response.candidate_id);
    if (!dependencies.current()) return;
    dependencies.setCandidate(candidate);
    await dependencies.loadModelPreview(dependencies.projectId, response.candidate_id, dependencies.current);
    if (!dependencies.current()) return;

    dependencies.renderWizardDownloads({ candidate_id: response.candidate_id, artifacts: response.artifacts });
    const volume = response.validation?.volume_mm3;
    if (volume) dependencies.setVolume(volume);

    const candidates = await dependencies.refreshCandidates();
    if (!dependencies.current()) return;
    if (hasCandidate(candidates, response.candidate_id)) {
      dependencies.setSelectedCandidateId(response.candidate_id);
    }
    dependencies.report("app.sendCopilotMessage.the.ai.assistant.updated.the.cad.model.to");
    return;
  }

  dependencies.report("app.sendCopilotMessage.ai.consultation.complete");
}
