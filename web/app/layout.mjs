export function setupStudioNavigation(document, window) {
  const $ = id => document.getElementById(id);
  const nav = $('studio-primary-nav');
  if (!nav) return;
  const advanced = $('advanced-tools-section');
  const modeToggle = $('studio-mode-toggle');
  const overview = $('projects-overview');
  const editor = $('editor-panel');
  const setView = view => {
    if (view === 'editor' || view === 'workflow') view = 'workspace';
    if (view === 'workspace' && editor?.dataset.hasProject !== 'true') view = 'projects';
    if (overview) overview.hidden = view !== 'projects';
    if (editor) {
      editor.dataset.active = String(view === 'workspace');
      editor.hidden = view !== 'workspace' || editor.dataset.hasProject !== 'true';
    }
    if (view === 'projects' && typeof window.dispatchEvent === 'function')
      window.dispatchEvent(new Event('scan2cad:projects-view'));
  };
  const syncMode = () => {
    if (!advanced || !modeToggle) return;
    modeToggle.setAttribute('aria-pressed', String(advanced.open));
    modeToggle.setAttribute('aria-expanded', String(advanced.open));
    modeToggle.setAttribute('aria-label', advanced.open
      ? 'Přepnout základní režim'
      : 'Přepnout pokročilý režim');
  };
  const revealTarget = () => {
    const id = window.location.hash.slice(1);
    const target = id ? $(id) : null;
    if (id === 'editor-panel') setView('workspace');
    else if (id === 'projects-overview') setView('projects');
    else if (id === 'pipeline-wizard' || id === 'wizard-saved-projects') setView('workspace');
    else if (id === 'studio-settings-panel') setView('settings');
    else if (!id) setView('projects');
    target?.closest('details')?.setAttribute('open', '');
    syncMode();
  };
  nav.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if (!link) return;
    const target = $(link.hash.slice(1));
    if (link.hash === '#editor-panel') setView('workspace');
    else if (link.hash === '#projects-overview') setView('projects');
    else if (link.hash === '#pipeline-wizard' || link.hash === '#wizard-saved-projects') setView('workspace');
    else if (link.hash === '#studio-settings-panel') setView('settings');
    target?.closest('details')?.setAttribute('open', '');
    syncMode();
  });
  modeToggle?.addEventListener('click', () => {
    if (!advanced) return;
    advanced.open = !advanced.open;
    syncMode();
  });
  advanced?.addEventListener('toggle', syncMode);
  window.addEventListener('hashchange', revealTarget);
  revealTarget();
}

export function setupEditorWorkspace(document) {
  const $ = id => document.getElementById(id);
  const sidebar = $('editor-sidebar');
  const sourceTree = $('editor-source-tree-content');
  const inspector = $('editor-inspector-content');
  const workflow = $('pipeline-wizard');
  if (!sidebar || !sourceTree || !inspector) return;
  const projects = $('projects-panel');
  const history = document.querySelector('.candidate-history-section');
  const analysis = $('analysis-family')?.closest('section');
  const confirmation = $('params')?.closest('section');
  if (projects) sourceTree.append(projects);
  if (history) sourceTree.append(history);
  if (workflow) inspector.append(workflow);
  if (analysis) inspector.append(analysis);
  if (confirmation) inspector.append(confirmation);

  const workspace = $('editor-workspace');
  const bindResizer = (id, variable, minimum, maximum, direction) => {
    const handle = $(id);
    if (!workspace || !handle) return;
    const current = () => Number.parseFloat(workspace.style.getPropertyValue(variable)) || Number(handle.getAttribute('aria-valuenow'));
    const update = value => {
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
    handle.addEventListener('keydown', event => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      update(current() + (event.key === 'ArrowRight' ? 16 : -16));
    });
  };
  bindResizer('editor-left-resizer', '--editor-left-width', 210, 360, 1);
  bindResizer('editor-right-resizer', '--editor-right-width', 260, 420, -1);
}

export function setupDiagnosticsDrawer(document, window) {
  const drawer = document.getElementById('jobs-diagnostics-drawer');
  if (!drawer) return;
  const media = window.matchMedia('(max-width: 750px)');
  const updateDrawer = event => { drawer.open = !event.matches; };
  media.addEventListener('change', updateDrawer);
  if (media.matches) drawer.open = false;
}
