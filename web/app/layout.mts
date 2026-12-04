import { t, onLocaleChange } from './i18n.mjs';

type StudioView = 'projects' | 'workspace' | 'settings';

type WorkspaceProject = { name?: string | null } | null;
type WorkspaceTextBinder = (element: Element | null, render: () => string) => unknown;

function isStudioView(value: string | undefined): value is StudioView {
  return value === 'projects' || value === 'workspace' || value === 'settings';
}

export function syncWorkspaceProjectVisibility(
  document: Document,
  project: WorkspaceProject,
  bindText: WorkspaceTextBinder,
  translate: (key: string) => string,
): void {
  const editor = document.getElementById('editor-panel');
  if (editor) {
    editor.dataset['hasProject'] = String(Boolean(project));
    editor.hidden = !project || editor.dataset['active'] !== 'true';
  }
  const title = document.getElementById('workspace-title');
  if (title) bindText(title, () => project?.name || translate('shell.workspace'));
}

/** View changes never recreate form controls or clear the active project. */
export function setupStudioNavigation(document: Document, window: Window): void {
  const $ = (id: string): HTMLElement | null => document.getElementById(id);
  const nav = $('studio-primary-nav');
  if (!nav) return;
  const overview = $('projects-overview');
  const editor = $('editor-panel');
  const settings = $('settings-view');
  const links = [...nav.querySelectorAll<HTMLAnchorElement>('a[data-view]')];
  const setView = (requested: StudioView, focus = false): void => {
    const needsProject = requested === 'workspace' && editor?.dataset['hasProject'] !== 'true';
    const view: StudioView = needsProject ? 'projects' : requested;
    if (overview) overview.hidden = view !== 'projects';
    if (settings) settings.hidden = view !== 'settings';
    if (editor) {
      editor.dataset['active'] = String(view === 'workspace');
      editor.hidden = view !== 'workspace';
    }
    for (const link of links) {
      if (link.dataset['view'] === view) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    document.body.dataset['studioView'] = view;
    if (view === 'projects') window.dispatchEvent(new Event('scan2cad:projects-view'));
    if (view === 'workspace') window.dispatchEvent(new Event('resize'));
    if (focus) {
      const heading: Record<StudioView, string> = { projects: 'projects-overview-title', workspace: 'workspace-title', settings: 'settings-title' };
      ($(needsProject ? 'projects-overview-name' : heading[view]) || $(heading[view]))?.focus({ preventScroll: true });
    }
  };
  const viewForHash = (hash: string): StudioView => {
    if (['#editor-panel', '#pipeline-wizard', '#wizard-saved-projects'].includes(hash)) return 'workspace';
    if (hash === '#studio-settings-panel' || hash === '#settings-view') return 'settings';
    return 'projects';
  };
  nav.addEventListener('click', (event: MouseEvent) => {
    const target = event.target;
    const link = target && typeof target === 'object' && typeof (target as Element).closest === 'function'
      ? (target as Element).closest<HTMLAnchorElement>('a[data-view]') : null;
    if (!link) return;
    const targetView = link.dataset['view'];
    if (!isStudioView(targetView)) return;
    event.preventDefault?.();
    const hash = targetView === 'workspace' && editor?.dataset['hasProject'] !== 'true'
      ? '#projects-overview' : link.hash;
    if (hash && window.location.hash !== hash) window.history?.pushState(null, '', hash);
    setView(targetView, true);
    document.documentElement.scrollTop = 0;
    document.body.scrollTop = 0;
  });
  window.addEventListener('hashchange', () => setView(viewForHash(window.location.hash)));
  window.addEventListener('popstate', () => setView(viewForHash(window.location.hash)));
  setView(viewForHash(window.location.hash));
}

/** Specialized operations are disclosed within the task that uses them. */
export function setWorkspaceStage(document: Document, stage: unknown): void {
  const selected = Number(stage);
  if (![1, 2, 3, 4].includes(selected)) return;
  const workspace = document.getElementById('editor-workspace');
  const changed = workspace?.dataset['workflowStage'] !== String(selected);
  if (workspace) workspace.dataset['workflowStage'] = String(selected);
  for (const panel of document.querySelectorAll<HTMLElement>('[data-workflow-stages]')) {
    panel.hidden = !panel.dataset['workflowStages']?.split(' ').includes(String(selected));
  }
  const tools = document.getElementById('advanced-tools-section');
  if (tools) {
    const available = [...tools.querySelectorAll<HTMLElement>('.context-tool')].some(panel => !panel.hidden);
    tools.hidden = !available;
    const shortcut = document.getElementById('workspace-stage-tools');
    if (shortcut) shortcut.hidden = !available;
  }
  // Each task starts at its heading; reopening a tool in the same task preserves scroll.
  if (changed) {
    const inspector = document.getElementById('editor-inspector');
    if (inspector) inspector.scrollTop = 0;
  }
}

export function setupEditorWorkspace(document: Document): void {
  const $ = (id: string): HTMLElement | null => document.getElementById(id);
  const sidebar = $('editor-sidebar');
  const sourceTree = $('editor-source-tree-content');
  const inspector = $('editor-inspector-content');
  if (!sidebar || !sourceTree || !inspector) return;
  const workspace = $('editor-workspace');
  const tools = document.getElementById('advanced-tools-section') as HTMLDetailsElement | null;
  const toolGrid = tools?.querySelector<HTMLElement>('.advanced-tools-grid');
  const settings = $('settings-content');
  const workflow = $('pipeline-wizard');
  const projects = $('projects-panel');
  const history = document.querySelector<HTMLElement>('.candidate-history-section');
  const labels: Array<[HTMLElement, string]> = [];
  const translatedSummary = (details: HTMLDetailsElement, key: string): HTMLElement => {
    const summary = document.createElement('summary');
    summary.dataset['i18n'] = key;
    summary.textContent = t(key);
    labels.push([summary, key]);
    details.prepend(summary);
    return summary;
  };
  const addTool = (content: HTMLElement | null | undefined, key: string, stages: string | null, destination: HTMLElement | null | undefined = toolGrid): HTMLDetailsElement | null => {
    if (!content || !destination) return null;
    const disclosure = document.createElement('details');
    disclosure.className = 'context-tool';
    disclosure.id = `context-${key.replace('tools.', '')}`;
    if (stages) disclosure.dataset['workflowStages'] = stages;
    translatedSummary(disclosure, key);
    disclosure.append(content);
    destination.append(disclosure);
    return disclosure;
  };

  if (projects) {
    addTool(projects, 'tools.project', null, sourceTree);
  }
  if (history) {
    // Keep selecting a saved version separate from editing or approving it.
    const review = $('wizard-review-quality') || $('wizard-step-4');
    const approval = document.createElement('section');
    approval.id = 'candidate-approval';
    approval.className = 'candidate-review-controls';
    for (const id of ['candidate-confirm', 'candidate-cannot-confirm-reason']) {
      const control = $(id);
      if (control) approval.append(control);
    }
    review?.append(approval);
    const edit = document.createElement('section');
    let current: Element | null = $('cad-feature-select');
    while (current && current.parentElement === history) {
      const next = current.nextElementSibling;
      edit.append(current);
      current = next;
    }
    if (edit.childElementCount) addTool(edit, 'tools.editModel', '4');
    addTool(history, 'tools.versions', null, sourceTree);
  }
  if (workflow) inspector.append(workflow);
  const saved = document.getElementById('wizard-saved-projects') as HTMLDetailsElement | null;
  if (saved) {
    sourceTree.prepend(saved);
    saved.open = true;
  }

  // Preserve the existing controls and event handlers; only their location changes.
  addTool($('file')?.closest('section'), 'tools.scans', '1 2');
  addTool($('scale')?.closest('section'), 'tools.scale', '2');
  addTool($('registration-panel'), 'tools.alignment', '2');
  addTool($('analysis-family')?.closest('section'), 'tools.shape', '3');
  addTool($('params')?.closest('section'), 'tools.parameters', '1 3 4');
  addTool($('design-around-panel'), 'tools.frame', '3 4');
  addTool($('constraint-panel'), 'tools.constraints', '1 3 4');
  addTool($('cad-compiler-panel'), 'tools.definition', '1 3 4');
  addTool($('pro-export-hub'), 'tools.exports', '4');
  const cleaning = document.getElementById('scan-cleaning-panel') as HTMLDetailsElement | null;
  if (cleaning) {
    cleaning.classList.add('context-tool');
    cleaning.dataset['workflowStages'] = '2';
    const summary = cleaning.querySelector('summary');
    if (summary) { summary.dataset['i18n'] = 'tools.clean'; summary.textContent = t('tools.clean'); labels.push([summary, 'tools.clean']); }
  }
  if (tools) inspector.append(tools);
  const toolShortcut = $('workspace-stage-tools');
  tools?.addEventListener('toggle', () => toolShortcut?.setAttribute('aria-expanded', String(tools.open)));
  toolShortcut?.addEventListener('click', () => {
    if (!tools || tools.hidden) return;
    tools.open = !tools.open;
    if (!tools.open) return;
    const summary = tools.querySelector('summary');
    summary?.scrollIntoView({ block: 'nearest' });
    summary?.focus({ preventScroll: true });
  });
  if (settings) {
    const ai = $('studio-settings-panel');
    if (ai) settings.append(ai);
    addTool($('backup-export')?.closest('section'), 'tools.backup', null, settings);
    addTool($('conpty-terminal-panel'), 'tools.terminal', null, settings);
  }
  const orientation = document.querySelector<HTMLElement>('.viewer-orientation');
  const layers = $('viewer-layer-options');
  if (orientation && layers) orientation.append(layers);
  onLocaleChange(() => { for (const [element, key] of labels) element.textContent = t(key); });

  const sourceToggle = $('workspace-sources-toggle');
  const leftResizer = $('editor-left-resizer');
  sourceToggle?.addEventListener('click', () => {
    const expanded = sourceToggle.getAttribute('aria-expanded') !== 'true';
    sourceToggle.setAttribute('aria-expanded', String(expanded));
    sidebar.hidden = !expanded;
    if (leftResizer) leftResizer.hidden = !expanded;
    if (workspace) workspace.dataset['sourcesCollapsed'] = String(!expanded);
    document.defaultView?.dispatchEvent(new Event('resize'));
  });

  // Narrow layouts keep the current task first, with direct keyboard-safe access to its preview.
  $('workspace-show-preview')?.addEventListener('click', () => {
    $('editor-main-column')?.scrollIntoView({ block: 'start' });
    const control = document.querySelector<HTMLElement>('#viewer-mode-controls button:not(:disabled)') || $('scan-viewport');
    control?.focus({ preventScroll: true });
  });
  $('workspace-return-to-task')?.addEventListener('click', () => {
    $('editor-inspector')?.scrollIntoView({ block: 'start' });
    $('workflow-stage-title')?.focus({ preventScroll: true });
  });

  // Dismiss small overlays without collapsing tools that contain ongoing edits.
  const popovers = [...document.querySelectorAll<HTMLDetailsElement>('.workspace-help, .viewer-extra-tools')];
  document.addEventListener?.('pointerdown', event => {
    for (const popover of popovers) {
      const target = event.target;
      if (popover.open && target && typeof target === 'object' && 'nodeType' in target && !popover.contains(target as Node)) popover.open = false;
    }
  });
  document.addEventListener?.('keydown', event => {
    if (event.key !== 'Escape') return;
    const open = popovers.find(popover => popover.open && popover.contains(document.activeElement));
    if (!open) return;
    open.open = false;
    open.querySelector('summary')?.focus();
    event.preventDefault();
  });

  const bindResizer = (id: string, variable: string, minimum: number, maximum: number, direction: number): void => {
    const handle = $(id);
    if (!workspace || !handle) return;
    const current = (): number => Number.parseFloat(workspace.style.getPropertyValue(variable)) || Number(handle.getAttribute('aria-valuenow'));
    const update = (value: number): void => {
      const size = Math.max(minimum, Math.min(maximum, value));
      workspace.style.setProperty(variable, `${size}px`);
      handle.setAttribute('aria-valuenow', String(Math.round(size)));
    };
    let startX = 0, startSize = 0;
    handle.addEventListener('pointerdown', event => {
      event.preventDefault();
      startX = event.clientX;
      startSize = current();
      handle.setPointerCapture?.(event.pointerId);
    });
    handle.addEventListener('pointermove', event => {
      if (!handle.hasPointerCapture?.(event.pointerId)) return;
      update(startSize + (event.clientX - startX) * direction);
    });
    handle.addEventListener('pointerup', event => {
      if (handle.hasPointerCapture?.(event.pointerId)) handle.releasePointerCapture?.(event.pointerId);
    });
    handle.addEventListener('keydown', event => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      update(current() + (event.key === 'ArrowRight' ? 16 : -16) * direction);
    });
  };
  bindResizer('editor-left-resizer', '--editor-left-width', 210, 360, 1);
  bindResizer('editor-right-resizer', '--editor-right-width', 300, 440, -1);
  setWorkspaceStage(document, 1);
}

export function setupDiagnosticsDrawer(document: Pick<Document, 'getElementById'>): void {
  const drawer = document.getElementById('jobs-diagnostics-drawer') as HTMLDetailsElement | null;
  if (drawer) drawer.open = false;
}
