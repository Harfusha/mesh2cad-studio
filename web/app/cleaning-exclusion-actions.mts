export interface CleaningExclusion {
  center: readonly [number, number, number];
  radius: number;
}

type AddExclusionError = 'empty' | 'invalid' | 'limit';

export interface CleaningExclusionDependencies {
  fields(): readonly string[];
  count(): number;
  add(exclusion: CleaningExclusion): void;
  render(): void;
  markChanged(): void;
  invalidInputError(reason: AddExclusionError): Error;
}

export function createAddCleaningExclusion(deps: CleaningExclusionDependencies): () => void {
  return () => {
    const fields = deps.fields();
    if (fields.length !== 4 || fields.some(value => value === '')) throw deps.invalidInputError('empty');
    const center: [number, number, number] = [Number(fields[0]), Number(fields[1]), Number(fields[2])];
    const radius = Number(fields[3]);
    if (!center.every(Number.isFinite) || !Number.isFinite(radius) || radius <= 0) throw deps.invalidInputError('invalid');
    if (deps.count() >= 32) throw deps.invalidInputError('limit');
    deps.add({ center, radius });
    deps.render();
    deps.markChanged();
  };
}

export interface PickCleaningExclusionDependencies {
  workflow(): { workflow_id?: string } | null | undefined;
  generation(): number;
  showBefore(): void;
  startPointSelection(callback: (point: readonly [number, number, number]) => void): boolean;
  setCoordinate(axis: 'x' | 'y' | 'z', value: number): void;
  showInstruction(): void;
  focusRadius(): void;
  reportStarted(): void;
  unavailableWorkflowError(): Error;
  unavailablePreviewError(): Error;
}

export function createPickCleaningExclusion(deps: PickCleaningExclusionDependencies): () => Promise<void> {
  return async () => {
    const workflow = deps.workflow();
    if (!workflow?.workflow_id) throw deps.unavailableWorkflowError();
    const generation = deps.generation();
    deps.showBefore();
    const started = deps.startPointSelection(point => {
      if (deps.workflow() !== workflow || deps.generation() !== generation) return;
      deps.setCoordinate('x', Number(point[0].toFixed(6)));
      deps.setCoordinate('y', Number(point[1].toFixed(6)));
      deps.setCoordinate('z', Number(point[2].toFixed(6)));
      deps.showInstruction();
      deps.focusRadius();
    });
    if (!started) throw deps.unavailablePreviewError();
    deps.reportStarted();
  };
}
