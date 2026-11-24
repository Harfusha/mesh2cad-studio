export function setupStudioNavigation(document, window) {
  const $ = id => document.getElementById(id);
  const nav = $('studio-primary-nav');
  if (!nav) return;
  const advanced = $('advanced-tools-section');
  const modeToggle = $('studio-mode-toggle');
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
    target?.closest('details')?.setAttribute('open', '');
    syncMode();
  };
  nav.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if (!link) return;
    const target = $(link.hash.slice(1));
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
  const inspector = $('editor-inspector');
  if (!sidebar || !inspector) return;
  const projects = $('projects-panel');
  const history = document.querySelector('.candidate-history-section');
  const analysis = $('analysis-family')?.closest('section');
  const confirmation = $('params')?.closest('section');
  if (projects) sidebar.append(projects);
  if (history) sidebar.append(history);
  if (analysis) inspector.append(analysis);
  if (confirmation) inspector.append(confirmation);
}

export function setupDiagnosticsDrawer(document, window) {
  const drawer = document.getElementById('jobs-diagnostics-drawer');
  if (!drawer) return;
  const media = window.matchMedia('(max-width: 750px)');
  const updateDrawer = event => { drawer.open = !event.matches; };
  media.addEventListener('change', updateDrawer);
  if (media.matches) drawer.open = false;
}
