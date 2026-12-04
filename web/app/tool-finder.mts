import { t, getLocale, onLocaleChange } from './i18n.mjs';
import { messages } from './locales/tool-search.mjs';
import { searchTools, toolStage, toolUnavailableReason, type StudioTool, type ToolContext } from './tool-catalog.mjs';

/** Open disclosures only. Runtime hidden/disabled gates are never overridden. */
export function revealToolTarget(document: Document, tool: Pick<StudioTool, 'target'>): HTMLElement | null {
  const target = document.querySelector<HTMLElement>(tool.target);
  if (!target) return null;
  for (let node = target.parentElement; node; node = node.parentElement) {
    if (node.tagName === 'DETAILS') (node as HTMLDetailsElement).open = true;
  }
  if (target.closest('[hidden]')) return null;
  const destination = 'disabled' in target && Boolean(target['disabled'])
    ? target.closest('details')?.querySelector<HTMLElement>('summary')
    : target;
  if (!destination) return null;
  if (!destination.matches('button, input, select, textarea, a[href], summary, [tabindex]')) {
    destination.tabIndex = -1;
  }
  destination.scrollIntoView({ block: 'nearest', behavior: 'instant' });
  destination.focus({ preventScroll: true });
  return destination;
}

interface ToolFinderOptions {
  getContext: () => ToolContext;
  navigateStage: (stage: number) => void;
}

export interface ToolFinderController {
  open: () => void;
  dialog: HTMLDialogElement;
  render: () => void;
}

export function setupToolFinder(document: Document, window: Window, { getContext, navigateStage }: ToolFinderOptions): ToolFinderController | null {
  const trigger = document.getElementById('studio-tool-search');
  if (!trigger) return null;
  const dialog = document.createElement('dialog');
  dialog.id = 'studio-tool-dialog';
  dialog.className = 'studio-tool-dialog';
  dialog.setAttribute('aria-labelledby', 'studio-tool-title');
  dialog.setAttribute('aria-describedby', 'studio-tool-hint');
  const header = document.createElement('div');
  header.className = 'studio-tool-dialog__header';
  const title = document.createElement('h2');
  title.id = 'studio-tool-title';
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'quiet-button';
  const query = document.createElement('input');
  query.type = 'search';
  query.id = 'studio-tool-query';
  query.autocomplete = 'off';
  query.spellcheck = false;
  const hint = document.createElement('p');
  hint.id = 'studio-tool-hint';
  hint.className = 'field-help';
  const results = document.createElement('div');
  results.id = 'studio-tool-results';
  const resultStatus = document.createElement('p');
  resultStatus.id = 'studio-tool-result-status';
  resultStatus.className = 'studio-tool-result-count';
  resultStatus.setAttribute('role', 'status');
  resultStatus.setAttribute('aria-live', 'polite');
  resultStatus.setAttribute('aria-atomic', 'true');
  const empty = document.createElement('p');
  empty.id = 'studio-tool-empty';
  header.append(title, close);
  dialog.append(header, query, hint, resultStatus, results, empty);
  document.body.append(dialog);
  let previousFocus: Element | null = null;
  let navigating = false;

  const render = (): void => {
    const focusedId = document.activeElement?.getAttribute('data-tool-id');
    title.textContent = t('toolSearch.title');
    close.textContent = t('toolSearch.close');
    query.placeholder = t('toolSearch.placeholder');
    query.setAttribute('aria-label', t('toolSearch.placeholder'));
    hint.textContent = t('toolSearch.hint');
    empty.textContent = t('toolSearch.empty');
    const context = getContext();
    const other = getLocale() === 'en' ? 'cs' : 'en';
    const matches = searchTools(query.value, context, t, key => messages[other][key] || key);
    resultStatus.textContent = t('toolSearch.resultCount').replace('{count}', String(matches.length));
    results.replaceChildren();
    empty.hidden = matches.length > 0;
    for (const { tool, reason } of matches) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'studio-tool-result';
      button.dataset['toolId'] = tool.id;
      button.setAttribute('aria-disabled', String(Boolean(reason)));
      const name = document.createElement('span');
      name.className = 'studio-tool-result__title';
      name.textContent = t(tool.key);
      const meta = document.createElement('span');
      meta.className = 'studio-tool-result__meta';
      meta.textContent = t(`toolSearch.group.${tool.group}`);
      button.append(name, meta);
      if (reason) {
        const explanation = document.createElement('span');
        explanation.className = 'studio-tool-result__reason';
        explanation.textContent = t(reason);
        button.append(explanation);
      }
      button.addEventListener('click', () => {
        const current = getContext();
        // Re-evaluate at activation: a job/selection can change while search is open.
        if (toolUnavailableReason(tool, current)) { render(); return; }
        if (tool.view) document.querySelector<HTMLElement>(`#studio-primary-nav a[data-view="${tool.view}"]`)?.click();
        const stage = toolStage(tool, current);
        if (stage !== null) navigateStage(stage);
        if (tool.sidebar && document.getElementById('editor-workspace')?.dataset['sourcesCollapsed'] === 'true') {
          document.getElementById('workspace-sources-toggle')?.click();
        }
        // Modal inertness prevents focus until close. Verify visibility first.
        const target = document.querySelector<HTMLElement>(tool.target);
        if (!target || target.closest('[hidden]')) {
          hint.textContent = t('toolSearch.unavailable');
          return;
        }
        navigating = true;
        dialog.close();
        revealToolTarget(document, tool);
      });
      results.append(button);
    }
    if (focusedId) results.querySelector<HTMLElement>(`[data-tool-id="${focusedId}"]`)?.focus();
  };
  const open = (): void => {
    if (dialog.open) { query.focus(); return; }
    // Do not stack over another native modal operation.
    if (document.querySelector('dialog[open]')) return;
    previousFocus = document.activeElement;
    navigating = false;
    query.value = '';
    render();
    dialog.showModal();
    query.focus();
    results.scrollTop = 0;
  };
  trigger.addEventListener('click', open);
  trigger.setAttribute('aria-haspopup', 'dialog');
  trigger.setAttribute('aria-keyshortcuts', 'Control+k Meta+k');
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    if (!navigating && previousFocus?.isConnected && previousFocus instanceof HTMLElement) previousFocus.focus({ preventScroll: true });
  });
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
  });
  query.addEventListener('input', render);
  dialog.addEventListener('keydown', event => {
    const buttons = [...results.querySelectorAll<HTMLButtonElement>('button')];
    if (event.key === 'Escape') {
      // Search inputs otherwise consume Escape to clear their value first.
      event.preventDefault();
      dialog.close();
    } else if (event.key === 'Enter' && event.target === query) {
      event.preventDefault();
      buttons[0]?.click();
    } else if (['ArrowDown', 'ArrowUp'].includes(event.key) && (event.target === query || event.target instanceof Node && results.contains(event.target))) {
      event.preventDefault();
      const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
      const next = event.key === 'ArrowDown' ? Math.min(index + 1, buttons.length - 1) : index - 1;
      if (next < 0) query.focus(); else buttons[next]?.focus();
    }
  });
  window.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.isComposing && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      open();
    }
  });
  onLocaleChange(() => { if (dialog.open) render(); });
  return { open, dialog, render };
}
