import type { CandidateResultDocument } from './candidate-result.mjs';

type DataRecord = Record<string, unknown>;

export interface CandidateRebuildModel extends CandidateResultDocument {
  cad_ir: {
    family: string;
    parameters: Record<string, { value: unknown }>;
  };
}

interface CandidateRebuildResult {
  revision: number;
  candidate_id: string;
  validation: unknown;
  artifacts: unknown;
}

export interface CandidateRebuildDependencies {
  currentProjectId(): string | null;
  currentCandidate(): CandidateResultDocument | null;
  projectGeneration(): number;
  candidateGeneration(): number;
  confirmed(): boolean;
  unlocked(): boolean;
  parameterKeys(family: string): readonly string[];
  value(key: string): string;
  revision(): number;
  updateRevision(revision: number): void;
  api(path: string, method: "POST", body: unknown): Promise<unknown>;
  clearConfirmation(): void;
  bindValidation(render: () => string): void;
  showDownloads(artifacts: unknown): void;
  refreshCandidates(): Promise<unknown>;
  readCandidateForReview(projectId: string, candidateId: string): Promise<CandidateResultDocument>;
  renderReviewedCandidate(candidate: CandidateRebuildModel, validation: unknown): void;
  loadCandidatePreviews(
    candidate: CandidateRebuildModel,
    projectId: string,
    candidateId: string,
    isCurrent: () => boolean,
  ): void;
  translate(key: string): string;
  localizedError(render: () => string): Error;
  report(message: () => string): void;
}

function record(value: unknown): DataRecord | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value) ? value as DataRecord : null;
}

function readCandidate(value: CandidateResultDocument): CandidateRebuildModel {
  const cadIr = record(value['cad_ir']);
  const parameters = record(cadIr?.['parameters']);
  if (typeof cadIr?.['family'] !== 'string' || !parameters) {
    throw new TypeError('Selected candidate has no editable CAD parameters.');
  }
  for (const [key, parameterValue] of Object.entries(parameters)) {
    const parameter = record(parameterValue);
    if (!parameter || !('value' in parameter)) throw new TypeError(`Candidate parameter ${key} is invalid.`);
  }
  return { ...value, cad_ir: { family: cadIr['family'], parameters: parameters as CandidateRebuildModel['cad_ir']['parameters'] } };
}

function readBuildResult(value: unknown): CandidateRebuildResult {
  const result = record(value);
  if (!result || typeof result['revision'] !== 'number' || !Number.isSafeInteger(result['revision'])
    || result['revision'] < 0 || typeof result['candidate_id'] !== 'string' || result['candidate_id'].length === 0
    || !('validation' in result) || !('artifacts' in result)) {
    throw new TypeError('Candidate rebuild response is invalid.');
  }
  return value as CandidateRebuildResult;
}

export function createCandidateRebuildAction(dependencies: CandidateRebuildDependencies): () => Promise<void> {
  return async () => {
    const currentCandidate = dependencies.currentCandidate();
    if (!currentCandidate || !dependencies.confirmed() || !dependencies.unlocked()) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.explicitly.unlock.the.edited.parameters.and.confirm.the"));
    }
    const candidate = readCandidate(currentCandidate);

    const changes: Record<string, number> = {};
    for (const key of dependencies.parameterKeys(candidate.cad_ir.family)) {
      const value = Number(dependencies.value(key));
      const previous = Number(candidate.cad_ir.parameters[key]?.value);
      if (!Number.isFinite(value) || value <= 0 || !Number.isFinite(previous) || previous <= 0) {
        throw dependencies.localizedError(() => dependencies.translate("app.module.invalid.dimension") + key);
      }
      if (Math.abs(value - previous) > 1e-8) changes[key] = value;
    }
    if (Object.keys(changes).length === 0) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.no.parameters.have.changed"));
    }

    const projectId = dependencies.currentProjectId();
    if (!projectId) throw dependencies.localizedError(() => dependencies.translate("app.module.choose.a.model.to.edit"));
    const candidateId = candidate.candidate_id;
    const projectGeneration = dependencies.projectGeneration();
    const candidateGeneration = dependencies.candidateGeneration();
    const sameProject = () => dependencies.currentProjectId() === projectId
      && dependencies.projectGeneration() === projectGeneration;
    const sameSelection = () => sameProject() && dependencies.candidateGeneration() === candidateGeneration;
    const result = readBuildResult(await dependencies.api(
      `/projects/${projectId}/cad/candidates/${candidateId}/rebuild`,
      "POST",
      {
        expected_revision: dependencies.revision(),
        changes,
        unlock_parameters: Object.keys(changes),
        user_confirmed: true,
      },
    ));
    if (!sameProject()) return;
    if (result.revision > dependencies.revision()) dependencies.updateRevision(result.revision);
    if (!sameSelection() || dependencies.currentCandidate()?.candidate_id !== candidateId) {
      await dependencies.refreshCandidates();
      return;
    }

    dependencies.clearConfirmation();
    dependencies.bindValidation(() => JSON.stringify(result.validation, null, 2));
    dependencies.showDownloads(result.artifacts);
    await dependencies.refreshCandidates();
    if (!sameSelection() || dependencies.currentCandidate()?.candidate_id !== candidateId) return;
    const updated = await dependencies.readCandidateForReview(projectId, result.candidate_id);
    if (!sameSelection() || dependencies.currentCandidate()?.candidate_id !== candidateId) return;
    const updatedModel = readCandidate(updated);
    dependencies.renderReviewedCandidate(updatedModel, updatedModel.validation);
    void dependencies.loadCandidatePreviews(updatedModel, projectId, result.candidate_id,
      () => sameSelection() && dependencies.currentCandidate()?.candidate_id === result.candidate_id);
    dependencies.report(() => dependencies.translate("app.module.new.cad.model") + result.candidate_id
      + dependencies.translate("app.module.created.original") + candidateId + dependencies.translate("app.module.preserved"));
  };
}
