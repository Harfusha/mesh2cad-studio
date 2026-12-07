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
  api<T>(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<T>;
  run(operation: () => Promise<void>, isCurrent: () => boolean): unknown;
  onCompiled(result: CompilerBuildResult, isCurrent: () => boolean): void;
  report(render: () => string): void;
}

export function createCompilerBuildAction(dependencies: CompilerBuildActionDependencies) {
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
        const result = await dependencies.api<CompilerBuildResult>(`/projects/${projectId}/cad/compile`, 'POST', {
          expected_revision: dependencies.revision(),
          cad_ir: cadIr,
          user_confirmed: true,
        });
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
