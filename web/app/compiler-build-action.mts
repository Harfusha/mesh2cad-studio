interface CompilerBuildResult {
  candidate_id: string;
  revision: number;
  validation: unknown;
  artifacts?: Readonly<Record<string, { url: string; sha256: string }>>;
}

interface CompilerBuildActionDependencies {
  projectId(): string | null | undefined;
  projectGeneration(): number;
  confirmed(): boolean;
  cadIrJson(): string;
  revision(): number;
  updateRevision(revision: number): void;
  setConfirmed(confirmed: boolean): void;
  pending(): boolean;
  setPending(pending: boolean): void;
  refreshControls(): void;
  bindValidation(render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  localizedError(render: () => string): Error;
  api(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<unknown>;
  run(operation: () => Promise<void>, isCurrent: () => boolean): unknown;
  onCompiled(result: CompilerBuildResult, isCurrent: () => boolean): void;
  report(render: () => string): void;
}

export function createCompilerBuildAction(dependencies: CompilerBuildActionDependencies) {
  function buildResult(value: unknown): CompilerBuildResult {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) {
      throw new TypeError('Compiler build response must be an object.');
    }
    const result = value as Record<string, unknown>;
    if (typeof result['candidate_id'] !== 'string' || result['candidate_id'].length === 0
      || typeof result['revision'] !== 'number' || !Number.isSafeInteger(result['revision']) || result['revision'] < 0
      || !Object.hasOwn(result, 'validation')) {
      throw new TypeError('Compiler build response is missing required fields.');
    }
    const artifacts = result['artifacts'];
    if (artifacts !== undefined && (typeof artifacts !== 'object' || artifacts === null || Array.isArray(artifacts)
      || !Object.values(artifacts).every(item => typeof item === 'object' && item !== null
        && typeof (item as Record<string, unknown>)['url'] === 'string'
        && typeof (item as Record<string, unknown>)['sha256'] === 'string'))) {
      throw new TypeError('Compiler build artifacts response is invalid.');
    }
    return value as CompilerBuildResult;
  }

  async function build(): Promise<void> {
    if (dependencies.pending()) return;
    const projectId = dependencies.projectId();
    const generation = dependencies.projectGeneration();
    const isCurrent = () => dependencies.projectId() === projectId
      && dependencies.projectGeneration() === generation;

    await dependencies.run(async () => {
      if (!projectId) throw dependencies.localizedError(() => dependencies.translate('app.revision.create.or.open.a.project'));
      if (!dependencies.confirmed()) {
        throw dependencies.localizedError(() => dependencies.translate('app.module.explicitly.confirm.building.the.cad.model'));
      }
      const cadIr: unknown = JSON.parse(dependencies.cadIrJson());
      dependencies.setPending(true);
      dependencies.refreshControls();
      dependencies.bindValidation(() => dependencies.translate('compiler.building'));
      try {
        const result = buildResult(await dependencies.api(`/projects/${projectId}/cad/compile`, 'POST', {
          expected_revision: dependencies.revision(),
          cad_ir: cadIr,
          user_confirmed: true,
        }));
        if (!isCurrent()) return;
        dependencies.updateRevision(result.revision);
        dependencies.setConfirmed(false);
        dependencies.bindValidation(() => JSON.stringify(result.validation, null, 2));
        dependencies.onCompiled(result, isCurrent);
        dependencies.report(() => dependencies.translate('app.module.cad.model.compiled.and.verified', { p1: result.candidate_id }));
      } finally {
        dependencies.setPending(false);
        dependencies.refreshControls();
      }
    }, isCurrent);
  }

  return { build };
}
