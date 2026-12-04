import assert from 'node:assert/strict';
import test from 'node:test';
import { renderPhotoAnnotationList, type PhotoAnnotationListInput } from '../web/app/photo-annotation-list.mts';

class ElementMock {
  children: ElementMock[] = [];
  textContent = '';
  replaceChildren(...children: ElementMock[]): void { this.children = children; }
  append(child: ElementMock): void { this.children.push(child); }
}

function render(annotations: unknown, list: ElementMock | null = new ElementMock()) {
  const document = { createElement: () => new ElementMock() } as unknown as Document;
  let updated = 0;
  const input: PhotoAnnotationListInput = {
    document,
    list: list as unknown as HTMLElement | null,
    annotations,
    bindText: (element, renderText) => {
      if (element) element.textContent = renderText();
      return element;
    },
    annotationTypeLabel: type => `type:${String(type)}`,
    translate: (key, params = {}) => `${key}:${params['p1'] ?? ''}`,
    updateControls: () => { updated += 1; },
  };
  renderPhotoAnnotationList(input);
  return { list, updated: () => updated };
}

test('renders annotation labels, notes and correspondence counts as text', () => {
  const subject = render([{
    region_type: 'fixture', note: '<img src=x onerror=alert(1)>',
    scan_correspondences: [{}, {}],
  }]);

  assert.equal(subject.list?.children.length, 1);
  assert.equal(subject.list?.children[0]?.textContent,
    'type:fixture: <img src=x onerror=alert(1)> · app.renderPhotoAnnotationList.manual.2d.3d.correspondences:2');
  assert.equal(subject.updated(), 1);
});

test('shows empty copy for absent and malformed annotation data', () => {
  for (const annotations of [[], null, 'invalid']) {
    const subject = render(annotations);
    assert.equal(subject.list?.textContent, 'app.renderPhotoAnnotationList.no.marked.regions.yet:');
    assert.equal(subject.list?.children.length, 0);
    assert.equal(subject.updated(), 1);
  }
});

test('ignores malformed items and treats unknown region labels as plain text', () => {
  const subject = render([null, { region_type: '<script>', note: 12, scan_correspondences: 'bad' }]);

  assert.equal(subject.list?.children.length, 1);
  assert.equal(subject.list?.children[0]?.textContent, 'type:<script> · copy.photo.only:');
  assert.equal(subject.updated(), 1);
});

test('does nothing when list element is unavailable', () => {
  const subject = render([{ region_type: 'unknown' }], null);
  assert.equal(subject.updated(), 0);
});
