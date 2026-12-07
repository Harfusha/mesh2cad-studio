type DataRecord = Record<string, unknown>;

interface Artifact {
  id: string;
  sha256: string;
}

export interface ProExportHubDependencies {
  element(id: string): HTMLElement | null;
  button(id: string): HTMLButtonElement | null;
  editor(): HTMLTextAreaElement | null;
  projectId(): string | undefined;
  candidateId(): string | undefined;
  nextGeneration(): number;
  generation(): number;
  scriptBuildPending(): boolean;
  isOpenSurfaceCandidate(candidate: unknown): boolean;
  download(url: string, filename: string, sha256?: unknown, integrityRequired?: boolean): void | Promise<void>;
  fetch(url: string, init: RequestInit): Promise<Response>;
  writeClipboard(text: string): Promise<void>;
  setTimeout(callback: () => void, delay: number): unknown;
  bindText(element: Element | null, render: () => string): unknown;
  bindAttribute(element: Element | null, attribute: string, render: () => string): unknown;
  translate(key: string, values?: Record<string, string | number>): string;
  report(render: () => string): void;
}

function asRecord(value: unknown): DataRecord | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as DataRecord
    : null;
}

function asArtifact(value: unknown): Artifact | null {
  const artifact = asRecord(value);
  return typeof artifact?.['id'] === 'string' && typeof artifact['sha256'] === 'string'
    ? { id: artifact['id'], sha256: artifact['sha256'] }
    : null;
}

function extents(value: unknown): string {
  const bounds = asRecord(value);
  const minimum = bounds?.['min'];
  const maximum = bounds?.['max'];
  if (!Array.isArray(minimum) || !Array.isArray(maximum) || minimum.length !== 3 || maximum.length !== 3
    || !minimum.every(Number.isFinite) || !maximum.every(Number.isFinite)) return '—';
  const sizes = minimum.map((coordinate, index) => Math.abs((maximum[index] as number) - coordinate));
  return `${sizes.map(size => size.toFixed(1)).join(' × ')} mm`;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function createProExportHubUpdater(deps: ProExportHubDependencies) {
  return function updateProExportHub(candidateValue: unknown): void {
    const hub = deps.element('pro-export-hub');
    const candidate = asRecord(candidateValue);
    if (!hub || !candidate) return;

    const generation = deps.nextGeneration();
    hub.hidden = false;
    const projectId = deps.projectId();
    const candidateId = typeof candidate['candidate_id'] === 'string' ? candidate['candidate_id'] : undefined;
    const artifacts = asRecord(candidate['artifacts']) ?? {};
    const validation = asRecord(candidate['validation']);
    const cadIr = asRecord(candidate['cad_ir']);
    const bounds = validation?.['bounds'] || cadIr?.['bounds'];
    const measuredVolume = Number(validation?.['volume_mm3']);
    const volume = validation?.['status'] === 'VALID' && Number.isFinite(measuredVolume) && measuredVolume > 0
      ? `${(measuredVolume / 1000).toFixed(2)} cm³`
      : '—';
    const metricExtents = deps.element('metric-extents');
    if (metricExtents) deps.bindText(metricExtents, () => extents(bounds));
    const metricVolume = deps.element('metric-volume');
    if (metricVolume) deps.bindText(metricVolume, () => volume);

    const step = asArtifact(artifacts['model.step']);
    const stepButton = deps.button('hub-export-step');
    if (stepButton) {
      stepButton.disabled = !step;
      stepButton.onclick = () => {
        if (step && projectId) void deps.download(`/api/v1/projects/${projectId}/artifacts/${step.id}`, 'model.step', step.sha256, true);
      };
    }

    const stl = asArtifact(artifacts['model.stl']);
    const stlButton = deps.button('hub-export-stl');
    if (stlButton) {
      stlButton.disabled = !stl;
      stlButton.onclick = () => {
        if (stl && projectId) void deps.download(`/api/v1/projects/${projectId}/artifacts/${stl.id}`, 'model.stl', stl.sha256, true);
      };
    }

    const dxfButton = deps.button('hub-export-dxf');
    if (dxfButton) {
      dxfButton.disabled = deps.isOpenSurfaceCandidate(candidate);
      dxfButton.onclick = () => {
        if (projectId && candidateId) void deps.download(`/api/v1/projects/${projectId}/cad/candidates/${candidateId}/dxf`, 'model.dxf');
      };
    }

    const meshScript = asArtifact(artifacts['model.mesh.py']);
    const pythonScript = meshScript ?? asArtifact(artifacts['model.py']);
    const scriptFilename = meshScript ? 'model.mesh.py' : 'model.py';
    const compileButton = deps.button('hub-compile-script');
    if (compileButton) {
      compileButton.disabled = deps.scriptBuildPending() || !pythonScript || Boolean(meshScript);
      deps.bindAttribute(compileButton, 'title', () => deps.translate(meshScript
        ? 'app.updateProExportHub.this.file.only.loads.a.mesh.it.cannot'
        : 'app.updateProExportHub.run.a.supported.cad.script.and.create.a'));
    }
    const editor = deps.editor();
    if (editor) deps.bindAttribute(editor, 'placeholder', () => deps.translate(meshScript
      ? 'app.updateProExportHub.this.file.loads.a.triangle.mesh.it.is'
      : 'app.updateProExportHub.the.candidate.s.python.file.will.load.here'));

    const scriptButton = deps.button('hub-export-script');
    if (scriptButton) {
      scriptButton.disabled = !pythonScript;
      scriptButton.onclick = () => {
        if (pythonScript && projectId) {
          void deps.download(`/api/v1/projects/${projectId}/artifacts/${pythonScript.id}`, scriptFilename, pythonScript.sha256, true);
        }
      };
    }

    const copyButton = deps.button('hub-copy-script');
    if (!copyButton) return;
    copyButton.disabled = !pythonScript;
    if (!pythonScript && editor) {
      editor.value = '';
      editor.dataset['candidateId'] = candidateId ?? '';
    }
    if (editor && pythonScript && projectId) {
      editor.value = '';
      editor.dataset['candidateId'] = candidateId ?? '';
      void deps.fetch(`/api/v1/projects/${projectId}/artifacts/${pythonScript.id}`, { credentials: 'same-origin' })
        .then(response => response.ok ? response.text() : '')
        .then(text => {
          if (text && generation === deps.generation() && deps.projectId() === projectId
            && deps.candidateId() === candidateId && !editor.value) editor.value = text;
        })
        .catch(() => {});
    }
    copyButton.onclick = async () => {
      if (!pythonScript || !projectId) return;
      try {
        const response = await deps.fetch(`/api/v1/projects/${projectId}/artifacts/${pythonScript.id}`, { credentials: 'same-origin' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        await deps.writeClipboard(await response.text());
        const label = copyButton.querySelector('[data-i18n]') ?? copyButton;
        deps.bindText(label, () => deps.translate('app.updateProExportHub.copied'));
        deps.setTimeout(() => deps.bindText(label, () => deps.translate('ui.hub-copy-script.copy.python')), 2000);
        deps.report(() => deps.translate('app.updateProExportHub.the.candidate.s.python.file.was.copied.to'));
      } catch (error: unknown) {
        deps.report(() => deps.translate('app.updateProExportHub.copy.failed', { p1: errorText(error) }));
      }
    };
  };
}
