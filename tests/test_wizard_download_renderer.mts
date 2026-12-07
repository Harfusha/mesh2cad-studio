import assert from 'node:assert/strict';
import test from 'node:test';
import { createWizardDownloadRenderer, type WizardDownloadRendererDependencies } from '../web/app/wizard-download-options.mts';

class NodeMock {
  tagName = '';
  type = '';
  className = '';
  id = '';
  href = '';
  download = '';
  textContent = '';
  childElementCount = 0;
  open = false;
  onclick: (() => void) | null = null;
  children: NodeMock[] = [];
  attributes = new Map<string, string>();
  classList = { add: (value: string): void => { this.className += ` ${value}`; } };
  setAttribute(name: string, value: string): void { this.attributes.set(name, value); }
  append(...children: NodeMock[]): void { this.children.push(...children); this.childElementCount = this.children.length; }
  appendChild(child: NodeMock): void { this.append(child); }
  replaceChildren(): void { this.children = []; this.childElementCount = 0; }
  querySelector(selector: string): NodeMock | null { return selector === '.is-primary' && this.children.some(child => child.className.includes('is-primary')) ? this.children[0] ?? null : null; }
}

function fixture(overrides: Partial<WizardDownloadRendererDependencies> = {}) {
  const grid = new NodeMock();
  const calls: unknown[][] = [];
  const deps: WizardDownloadRendererDependencies = {
    grid: () => grid as unknown as HTMLElement,
    document: { createElement: (tag: string) => Object.assign(new NodeMock(), { tagName: tag }) as unknown as HTMLElement } as unknown as Pick<Document, 'createElement'>,
    projectId: () => 'project-a',
    openSurface: () => false,
    translate: key => key,
    bindText: (element, render) => { if (element) (element as unknown as NodeMock).textContent = render(); },
    bindAttribute: (element, name, render) => { element?.setAttribute(name, render()); },
    download: (...args) => { calls.push(['download', ...args]); },
    updateProExportHub: document => calls.push(['update-export', document]),
    ...overrides,
  };
  return { grid, calls, render: createWizardDownloadRenderer(deps) };
}

test('renders keyboard-accessible verified STEP card and grouped additional formats', () => {
  const subject = fixture();
  const candidate = { candidate_id: 'candidate-a', artifacts: {
    'model.step': { id: 'step-a', sha256: 'step-hash' }, 'model.stl': { id: 'stl-a', sha256: 'stl-hash' },
  } };
  subject.render(candidate);
  assert.equal(subject.grid.children[0]?.type, 'button');
  assert.equal(subject.grid.children[0]?.attributes.get('aria-label'), 'workflow.downloadModelStep');
  assert.equal(subject.grid.children[0]?.className.includes('is-primary'), true);
  const details = subject.grid.children.at(-1);
  assert.equal(details?.tagName, 'details');
  assert.deepEqual(subject.calls.at(-1), ['update-export', candidate]);
  subject.grid.children[0]?.onclick?.();
  assert.deepEqual(subject.calls.find(call => call[0] === 'download'), [
    'download', '/api/v1/projects/project-a/artifacts/step-a', 'model.step', 'step-hash', true,
  ]);
});

test('removes DXF for an open surface and leaves STEP wording explicit', () => {
  const subject = fixture({ openSurface: () => true });
  subject.render({ candidate_id: 'surface-a', artifacts: { 'model.step': { id: 'step-a' } } });
  assert.equal(subject.grid.children.length, 2);
  assert.equal(subject.grid.children[0]?.children[1]?.children[0]?.textContent, 'app.renderWizardDownloads.open.surface.step');
  assert.equal(subject.grid.children.some(card => card.attributes.get('aria-label')?.includes('DXF')), false);
});

test('does nothing when the download grid is absent', () => {
  const subject = fixture({ grid: () => null });
  subject.render({ candidate_id: 'candidate-a' });
  assert.deepEqual(subject.calls, []);
});
