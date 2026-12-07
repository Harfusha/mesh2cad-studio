import type { ApiClient } from './api-client.mjs';
import type { CandidateResultAssessment, CandidateResultDocument } from './candidate-result.mjs';

interface Dependencies {
  candidate(): CandidateResultDocument | null;
  project(): { id: string } | null;
  projectGeneration(): number;
  candidateGeneration(): number;
  revision(): number;
  api: ApiClient;
  updateRevision(revision: number): void;
  renderCandidate(candidate: CandidateResultDocument): void;
  localizedError(message: () => string): Error;
  translate(key: string): string;
  report(message: () => string): void;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function revision(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

export function createCandidateConfirmation(deps: Dependencies): () => Promise<void> {
  return async () => {
    const candidate = deps.candidate();
    const project = deps.project();
    const assessment = candidate?.result_assessment;
    const hash = assessment?.['candidate_sha256'];
    if (!candidate?.candidate_id || !project?.id || !assessment
        || assessment.geometry_status !== 'VALID_BREP'
        || assessment.validation_status !== 'VALID'
        || assessment.transport_status !== 'STEP_ROUNDTRIP_VALID'
        || typeof hash !== 'string' || !/^[\da-f]{64}$/i.test(hash)) {
      throw deps.localizedError(() => deps.translate('app.module.only.a.candidate.with.verified.brep.geometry.and'));
    }

    const projectGeneration = deps.projectGeneration();
    const candidateGeneration = deps.candidateGeneration();
    const isCurrent = () => deps.project()?.id === project.id
      && deps.projectGeneration() === projectGeneration
      && deps.candidateGeneration() === candidateGeneration
      && deps.candidate() === candidate;
    const response = record(await deps.api(`/projects/${project.id}/cad/candidates/${candidate.candidate_id}/confirm`, 'POST', {
      expected_revision: deps.revision(),
      candidate_sha256: hash,
    }));
    if (!isCurrent()) return;

    const nextRevision = revision(response?.['revision']);
    const resultAssessment = record(response?.['result_assessment']);
    if (nextRevision === null || !resultAssessment || resultAssessment['candidate_sha256'] !== hash) {
      throw deps.localizedError(() => deps.translate('copy.file.error'));
    }
    deps.updateRevision(nextRevision);
    candidate.validation = { ...(candidate.validation ?? {}), ...response };
    candidate.result_assessment = resultAssessment as CandidateResultAssessment;
    deps.renderCandidate(candidate);
    deps.report(() => deps.translate('app.module.you.confirmed.the.exact.verified.cad.candidate'));
  };
}
