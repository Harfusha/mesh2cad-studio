interface ConstraintActionsDependencies {
  value(id: string): string;
  projectId(): string | null | undefined;
  revision(): number;
  updateRevision(revision: number): void;
  api<T>(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<T>;
  bindReport(render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  report(render: () => string): void;
  localizedError(render: () => string): Error;
}

interface AddedConstraint { id: string; revision: number }
interface SolvedConstraints { status: string }

export function createConstraintActions(dependencies: ConstraintActionsDependencies) {
  const { value, projectId, api, bindReport, translate, report, localizedError } = dependencies;

  function requireProject(): string {
    const id = projectId();
    if (!id) throw localizedError(() => translate('app.revision.create.or.open.a.project'));
    return id;
  }

  async function add(): Promise<void> {
    const id = requireProject();
    const rawValue = value('const-val').trim();
    const parsedValue = Number(rawValue);
    const constraintValue: string | number = rawValue !== '' && !Number.isNaN(parsedValue)
      ? parsedValue
      : rawValue;
    const result = await api<AddedConstraint>(`/projects/${id}/constraints`, 'POST', {
      type: value('const-type'),
      target: value('const-target').trim(),
      operator: value('const-op'),
      value: constraintValue,
      description: value('const-desc').trim(),
      expected_revision: dependencies.revision(),
    });
    dependencies.updateRevision(result.revision);
    bindReport(() => JSON.stringify(result, null, 2));
    report(() => translate('app.module.constraint.added', { p1: result.id }));
  }

  async function list(): Promise<void> {
    const constraints = await api<readonly unknown[]>(`/projects/${requireProject()}/constraints`);
    bindReport(() => JSON.stringify(constraints, null, 2));
    report(() => translate('app.module.loaded.project.constraints', { p1: constraints.length }));
  }

  async function solve(): Promise<void> {
    const result = await api<SolvedConstraints>(`/projects/${requireProject()}/constraints/solve`, 'POST');
    bindReport(() => JSON.stringify(result, null, 2));
    report(() => translate('app.module.constraints.solved.status', { p1: result.status }));
  }

  return { add, list, solve };
}
