import type { LocalizedCopilotText } from "./localized-copilot-message.mjs";
import type { PendingCopilotChange } from "./copilot-change-preview.mjs";
import type { CandidateResultDocument } from "./candidate-result.mjs";
import type { StudioProject } from "./studio-state.mjs";

export type CopilotChangeProject = StudioProject;
export type CopilotChangeCandidate = CandidateResultDocument;

export interface CopilotChangeActionsDependencies {
  getPending(): PendingCopilotChange | null;
  setPending(proposal: PendingCopilotChange | null): void;
  currentProjectId(): string | null;
  projectGeneration(): number;
  candidateGeneration(): number;
  run(operation: () => Promise<void>): void;
  get(path: string): Promise<unknown>;
  post(path: string, body: Record<string, unknown>): Promise<unknown>;
  revision(): number;
  updateRevision(revision: number): void;
  readCandidateForReview(projectId: string, candidateId: string): Promise<CopilotChangeCandidate>;
  renderCandidate(candidate: CopilotChangeCandidate): void;
  setWizardResultCopy(candidate: CopilotChangeCandidate): void;
  renderWizardDownloads(candidate: CopilotChangeCandidate): void;
  setWizardStep(step: number): void;
  loadCandidatePreviews(
    candidate: CopilotChangeCandidate,
    projectId: string,
    candidateId: string,
    isCurrent: () => boolean,
  ): void;
  refreshCandidates(): Promise<unknown>;
  element(id: string): { hidden: boolean } | null;
  button(id: string): { hidden: boolean; disabled: boolean } | null;
  setStaleWarning(render: () => string): void;
  selectedCandidateId(): string | null;
  setSelectedCandidateId(candidateId: string): void;
  setCopilotInput(value: string | null): void;
  setProject(project: CopilotChangeProject): void;
  setCandidate(candidate: null): void;
  syncProjectVisibility(project: CopilotChangeProject): void;
  report(message: LocalizedCopilotText): void;
  translate(key: string, values?: { p1: string }): string;
  sendCopilotMessage(): void;
}

function errorDetails(error: unknown): { code: string; message: string } {
  if (typeof error !== "object" || error === null) return { code: "", message: String(error) };
  const record = error as { data?: { detail?: unknown }; message?: unknown };
  const detail = record.data?.detail;
  const code = typeof detail === "object" && detail !== null && "code" in detail
    ? detail.code
    : detail;
  return {
    code: String(code ?? ""),
    message: typeof record.message === "string" ? record.message : String(error),
  };
}

function parseProject(value: unknown): CopilotChangeProject {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new TypeError("Copilot change project response must be an object.");
  }
  const project = value as Record<string, unknown>;
  if (typeof project["id"] !== "string" || typeof project["name"] !== "string"
    || typeof project["revision"] !== "number" || !Number.isSafeInteger(project["revision"])
    || project["revision"] < 0) {
    throw new TypeError("Copilot change project response is missing required fields.");
  }
  return value as CopilotChangeProject;
}

function parseMutationResult(value: unknown): { revision: number; candidate_id?: string } {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new TypeError("Copilot change response must be an object.");
  }
  const result = value as Record<string, unknown>;
  if (typeof result["revision"] !== "number" || !Number.isSafeInteger(result["revision"])
    || result["revision"] < 0 || (result["candidate_id"] !== undefined && typeof result["candidate_id"] !== "string")) {
    throw new TypeError("Copilot change response is missing required fields.");
  }
  return {
    revision: result["revision"],
    ...(typeof result["candidate_id"] === "string" ? { candidate_id: result["candidate_id"] } : {}),
  };
}

function hasCandidate(value: unknown, candidateId: string): boolean {
  return Array.isArray(value) && value.some(candidate => typeof candidate === "object" && candidate !== null
    && !Array.isArray(candidate) && (candidate as Record<string, unknown>)["candidate_id"] === candidateId);
}

export function createCopilotChangeActions(dependencies: CopilotChangeActionsDependencies) {
  function confirm(): void {
    const pending = dependencies.getPending();
    const projectGeneration = dependencies.projectGeneration();
    const candidateGeneration = dependencies.candidateGeneration();
    const isCurrent = () => dependencies.getPending() === pending
      && dependencies.currentProjectId() === pending?.projectId
      && dependencies.projectGeneration() === projectGeneration
      && dependencies.candidateGeneration() === candidateGeneration;
    if (!pending || pending.projectId !== dependencies.currentProjectId()) {
      dependencies.report(() => dependencies.translate("app.confirmCopilotChange.the.proposal.is.no.longer.available.for.the"));
      return;
    }

    dependencies.run(async () => {
      try {
        const result = parseMutationResult(await dependencies.post(
          `/projects/${pending.projectId}/candidate-changes/${pending.proposalId}/confirm`,
          {
            candidate_id: pending.candidateId,
            expected_revision: dependencies.revision(),
            proposal_sha256: pending.proposalSha256,
            confirmed: true,
          },
        ));
        if (!isCurrent()) return;
        dependencies.updateRevision(result.revision);
        if (!result.candidate_id) throw new Error("Confirmed proposal did not return a candidate ID.");
        const candidate = await dependencies.readCandidateForReview(pending.projectId, result.candidate_id);
        if (!isCurrent()) return;
        dependencies.renderCandidate(candidate);
        dependencies.setWizardResultCopy(candidate);
        dependencies.renderWizardDownloads(candidate);
        dependencies.setWizardStep(4);
        dependencies.loadCandidatePreviews(candidate, pending.projectId, result.candidate_id, isCurrent);
        dependencies.setPending(null);
        const review = dependencies.element("copilot-change-review");
        if (review) review.hidden = true;
        const candidates = await dependencies.refreshCandidates();
        if (hasCandidate(candidates, result.candidate_id)) {
          dependencies.setSelectedCandidateId(result.candidate_id);
        }
        dependencies.report(() => dependencies.translate("app.confirmCopilotChange.new.cad.candidate.created.the.original.candidate.is"));
      } catch (error: unknown) {
        const details = errorDetails(error);
        const staleCodes = [
          "CANDIDATE_CHANGE_PROPOSAL_STALE",
          "CANDIDATE_CHANGE_PARENT_STALE",
          "PROJECT_REVISION_CONFLICT",
        ];
        if (staleCodes.some((code) => details.code.includes(code))) {
          pending.stale = true;
          pending.rebaseReady = false;
          dependencies.setStaleWarning(
            () => dependencies.translate("app.confirmCopilotChange.the.proposal.is.out.of.date.refresh.the"),
          );
          const confirmButton = dependencies.button("copilot-change-confirm");
          const rejectButton = dependencies.button("copilot-change-reject");
          const refreshButton = dependencies.button("copilot-change-refresh");
          if (confirmButton) confirmButton.disabled = true;
          if (rejectButton) rejectButton.disabled = true;
          if (refreshButton) refreshButton.hidden = false;
        }
        dependencies.report(() => dependencies.translate(
          "app.confirmCopilotChange.proposal.confirmation.failed",
          { p1: details.message },
        ));
      }
    });
  }

  function reject(): void {
    const pending = dependencies.getPending();
    if (!pending || pending.projectId !== dependencies.currentProjectId()) {
      dependencies.report(() => dependencies.translate("app.confirmCopilotChange.the.proposal.is.no.longer.available.for.the"));
      return;
    }
    dependencies.run(async () => {
      try {
        const result = parseMutationResult(await dependencies.post(
          `/projects/${pending.projectId}/candidate-changes/${pending.proposalId}/reject`,
          { expected_revision: dependencies.revision(), proposal_sha256: pending.proposalSha256 },
        ));
        dependencies.updateRevision(result.revision);
        dependencies.setPending(null);
        const review = dependencies.element("copilot-change-review");
        if (review) review.hidden = true;
        dependencies.report(() => dependencies.translate("app.rejectCopilotChange.change.proposal.rejected"));
      } catch (error: unknown) {
        const details = errorDetails(error);
        dependencies.report(() => dependencies.translate(
          "app.rejectCopilotChange.proposal.rejection.failed",
          { p1: details.message },
        ));
      }
    });
  }

  function refreshForRebase(): void {
    const pending = dependencies.getPending();
    if (!pending?.stale || pending.projectId !== dependencies.currentProjectId()) return;
    dependencies.run(async () => {
      const project = parseProject(await dependencies.get(`/projects/${pending.projectId}`));
      if (dependencies.getPending() !== pending || dependencies.currentProjectId() !== pending.projectId) return;
      dependencies.setProject(project);
      dependencies.syncProjectVisibility(project);
      dependencies.updateRevision(project.revision);
      dependencies.setCandidate(null);
      await dependencies.refreshCandidates();
      dependencies.setSelectedCandidateId("");
      pending.rebaseReady = true;
      pending.rebaseCandidateId = null;
      const rebase = dependencies.button("copilot-change-rebase");
      if (rebase) {
        rebase.disabled = true;
        rebase.hidden = false;
      }
      dependencies.report(() => dependencies.translate("app.refreshCopilotChangeForRebase.current.state.loaded.choose.a.model.from.history"));
    });
  }

  function rebase(): void {
    const pending = dependencies.getPending();
    const candidateId = dependencies.selectedCandidateId();
    if (!pending?.stale || !pending.rebaseReady || !candidateId || pending.rebaseCandidateId !== candidateId) return;
    dependencies.setCopilotInput(pending.intent);
    dependencies.sendCopilotMessage();
  }

  return { confirm, reject, refreshForRebase, rebase };
}
