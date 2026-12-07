import type { ApiClient } from "./api-client.mjs";

export interface CandidateAutotuneCandidate {
  candidate_id: string;
  cad_ir?: { family?: string | null } | null;
}

export interface CandidateAutotuneDependencies {
  currentProjectId(): string | null;
  selectedCandidateId(): string | null;
  currentCandidate(): CandidateAutotuneCandidate | null;
  projectGeneration(): number;
  candidateGeneration(): number;
  revision(): number;
  updateRevision(revision: number): void;
  api: ApiClient;
  showChangePreview(preview: unknown, message: string): void;
  report(message: () => string): void;
  translate(key: string, values?: { p1: string; p2: string; p3: string }): string;
  localizedError(render: () => string): Error;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export function createCandidateAutotuneAction(dependencies: CandidateAutotuneDependencies): () => Promise<void> {
  return async () => {
    const projectId = dependencies.currentProjectId();
    const candidateId = dependencies.selectedCandidateId();
    if (!projectId || !candidateId || dependencies.currentCandidate()?.candidate_id !== candidateId) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.load.the.candidate.you.selected"));
    }
    if (dependencies.currentCandidate()?.cad_ir?.family !== "PLATE_FOUR_HOLES") {
      throw dependencies.localizedError(() => dependencies.translate("app.module.auto.tune.is.available.only.for.a.plate"));
    }

    const projectGeneration = dependencies.projectGeneration();
    const candidateGeneration = dependencies.candidateGeneration();
    const expectedRevision = dependencies.revision();
    const stillCurrent = () => dependencies.currentProjectId() === projectId
      && dependencies.projectGeneration() === projectGeneration
      && dependencies.candidateGeneration() === candidateGeneration
      && dependencies.selectedCandidateId() === candidateId;
    const result = await dependencies.api(`/projects/${projectId}/cad/autotune`, "POST", {
      candidate_id: candidateId,
      expected_revision: expectedRevision,
    });
    if (!stillCurrent()) return;
    if (isRecord(result) && result["status"] === "NO_CHANGES") {
      dependencies.report(() => dependencies.translate("app.module.auto.tune.found.no.improvement.within.the.permitted"));
      return;
    }
    if (!isRecord(result) || result["status"] !== "PROPOSAL" || result["candidate_id"] !== candidateId
      || typeof result["proposal_id"] !== "string" || typeof result["proposal_revision"] !== "number"
      || !Number.isSafeInteger(result["proposal_revision"])) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.auto.tune.did.not.return.a.proposal.for"));
    }

    dependencies.updateRevision(result["proposal_revision"]);
    const preview = await dependencies.api(
      `/projects/${projectId}/candidate-changes/${result["proposal_id"]}?expected_revision=${encodeURIComponent(dependencies.revision())}`,
    );
    if (!stillCurrent()) return;
    const rawScore = result["autotune"];
    const score = isRecord(rawScore) ? rawScore : {};
    dependencies.showChangePreview(preview, dependencies.translate("app.module.auto.tune.estimated.rms.mm.points.this.is", {
      p1: Number(score["initial_rms_mm"]).toFixed(3),
      p2: Number(score["proposed_rms_mm"]).toFixed(3),
      p3: String(score["sample_count"]),
    }));
    dependencies.report(() => dependencies.translate("app.module.the.auto.tune.proposal.is.waiting.for.review"));
  };
}
