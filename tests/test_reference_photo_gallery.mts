import assert from 'node:assert/strict';
import test from 'node:test';
import {
  renderReferencePhotoGallery,
  type ReferencePhotoGalleryInput,
} from '../web/app/reference-photo-gallery.mts';

class ElementMock {
  children: ElementMock[] = [];
  dataset: Record<string, string> = {};
  attributes: Record<string, string> = {};
  hidden = false;
  open = false;
  textContent = '';
  className = '';
  type = '';
  src = '';
  loading = '';
  replaceChildren(...children: ElementMock[]): void { this.children = children; }
  append(...children: ElementMock[]): void { this.children.push(...children); }
  addEventListener(): void {}
  setAttribute(name: string, value: string): void { this.attributes[name] = value; }
  removeAttribute(name: string): void { delete this.attributes[name]; }
}

function harness(overrides: Partial<ReferencePhotoGalleryInput> = {}) {
  const document = { createElement: () => new ElementMock() } as unknown as Document;
  const gallery = new ElementMock();
  const compare = new ElementMock();
  const choices = new ElementMock();
  const preview = new ElementMock();
  const statuses: string[] = [];
  const selected: Array<{ projectId: string; photo: { photo_id: string; url: string; original_name: string } }> = [];
  const input: ReferencePhotoGalleryInput = {
    document,
    projectId: 'project-1',
    result: { photos: [
      { photo_id: 'photo-1', original_name: 'front.jpg', url: '/api/v1/projects/project-1/reference-photos/photo-1' },
      { photo_id: 'photo-2', original_name: 'rear.jpg', url: '/api/v1/projects/project-1/reference-photos/photo-2' },
    ] },
    gallery: gallery as unknown as HTMLElement,
    compare: compare as unknown as HTMLDetailsElement,
    choices: choices as unknown as HTMLElement,
    preview: preview as unknown as HTMLImageElement,
    bindText: (element, render) => { if (element) element.textContent = render(); return element; },
    bindAttribute: (element, name, render) => { if (element) element.setAttribute(name, render()); return element; },
    translate: (key, params = {}) => `${key}:${params['p1'] ?? ''}:${params['p2'] ?? ''}`,
    loadPhotoAnnotationEditor: async (projectId, photo) => { selected.push({ projectId, photo }); },
    setStatus: message => { statuses.push(message); },
    ...overrides,
  };
  return { render: () => renderReferencePhotoGallery(input), gallery, compare, choices, preview, statuses, selected };
}

test('preserves selected photo within the same project and builds accessible choices', () => {
  const subject = harness();
  subject.compare.dataset = { projectId: 'project-1', photoId: 'photo-2' };

  const result = subject.render();
  assert.equal(result.length, 2);
  assert.equal(subject.compare.dataset['projectId'], 'project-1');
  assert.equal(subject.compare.dataset['photoId'], 'photo-2');
  assert.equal(subject.compare.hidden, false);
  assert.equal(subject.choices.children.length, 2);
  assert.equal(subject.choices.children[0]?.attributes['aria-pressed'], 'false');
  assert.equal(subject.choices.children[1]?.attributes['aria-pressed'], 'true');
  assert.equal(subject.preview.src, '/api/v1/projects/project-1/reference-photos/photo-2');
  assert.deepEqual(subject.selected.map(item => item.photo.photo_id), ['photo-2']);
  assert.equal(subject.gallery.children.length, 2);
});

test('skips malformed photo IDs and URLs; keeps names as text', () => {
  const subject = harness({
    result: { photos: [
      { photo_id: 'bad/path', original_name: 'bad.jpg', url: '/api/v1/projects/project-1/reference-photos/bad/path' },
      { photo_id: 'external', original_name: 'external.jpg', url: 'https://example.invalid/photo.jpg' },
      { photo_id: 'photo-3', original_name: '<img src=x>', url: '/api/v1/projects/project-1/reference-photos/photo-3' },
    ] },
  });

  const result = subject.render();
  assert.equal(result.length, 1);
  assert.equal(subject.choices.children.length, 1);
  assert.equal(subject.gallery.children[0]?.children[1]?.textContent, '<img src=x>');
  assert.equal(subject.selected[0]?.photo.photo_id, 'photo-3');
});

test('clears comparison when no valid photos remain', () => {
  const subject = harness({ result: { photos: [] } });
  subject.compare.dataset = { projectId: 'project-1', photoId: 'photo-1' };
  const result = subject.render();
  assert.equal(result.length, 0);
  assert.equal(subject.compare.open, false);
  assert.equal(subject.compare.hidden, true);
  assert.equal(subject.compare.dataset['photoId'], '');
  assert.equal(subject.preview.attributes['src'], undefined);
  assert.equal(subject.gallery.children[0]?.textContent, 'app.refreshReferencePhotos.no.photos.yet::');
});
