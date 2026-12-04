import assert from 'node:assert/strict';
import test from 'node:test';
import { loadPhotoAnnotationImage } from '../web/app/photo-annotation-image.mts';

function imageHarness() {
  const image = {
    naturalWidth: 2400,
    naturalHeight: 1800,
    onload: null,
    onerror: null,
    src: '',
  } as unknown as HTMLImageElement;
  const canvas = { width: 0, height: 0 } as HTMLCanvasElement;
  let current = true;
  const loaded: HTMLImageElement[] = [];
  let errors = 0;
  const pending = loadPhotoAnnotationImage({
    canvas,
    createImage: () => image,
    isCurrent: () => current,
    onLoaded: loadedImage => { loaded.push(loadedImage); },
    onError: () => { errors += 1; },
    url: '/photo.jpg',
  });
  return {
    canvas,
    errors: () => errors,
    image,
    loaded,
    pending,
    setCurrent: (value: boolean) => { current = value; },
  };
}

test('bounds loaded image to 1200 by 900 and publishes image', async () => {
  const subject = imageHarness();
  assert.equal(subject.image.src, '/photo.jpg');
  subject.image.onload?.(new Event('load'));
  await subject.pending;
  assert.deepEqual([subject.canvas.width, subject.canvas.height], [1200, 900]);
  assert.deepEqual(subject.loaded, [subject.image]);
  assert.equal(subject.errors(), 0);
});

test('does not publish image after photo selection changes', async () => {
  const subject = imageHarness();
  subject.setCurrent(false);
  subject.image.onload?.(new Event('load'));
  await subject.pending;
  assert.deepEqual([subject.canvas.width, subject.canvas.height], [0, 0]);
  assert.deepEqual(subject.loaded, []);
});

test('reports image error only for current photo', async () => {
  const subject = imageHarness();
  subject.image.onerror?.(new Event('error'));
  await subject.pending;
  assert.equal(subject.errors(), 1);

  const stale = imageHarness();
  stale.setCurrent(false);
  stale.image.onerror?.(new Event('error'));
  await stale.pending;
  assert.equal(stale.errors(), 0);
});
