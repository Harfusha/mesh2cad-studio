export interface ReferencePhoto {
  photo_id: string;
  original_name: string;
  url: string;
}

export interface ReferencePhotoGalleryInput {
  document: Pick<Document, 'createElement'>;
  projectId: string;
  result: unknown;
  gallery: HTMLElement | null;
  compare: HTMLDetailsElement | null;
  choices: HTMLElement | null;
  preview: HTMLImageElement | null;
  bindText: (element: Element | null, render: () => string) => Element | null;
  bindAttribute: (element: Element | null, attribute: string, render: () => string) => Element | null;
  translate: (key: string, params?: Record<string, string | number | null | undefined>) => string;
  loadPhotoAnnotationEditor: (projectId: string, photo: ReferencePhoto) => Promise<void>;
  setStatus: (message: string) => void;
}

type JsonRecord = Record<string, unknown>;

const LOAD_FAILURE_KEY = 'app.selectPhoto.photo.annotations.could.not.be.loaded';

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function errorMessage(error: unknown): string | undefined {
  const message = record(error)?.['message'];
  return typeof message === 'string' && message.length > 0 ? message : undefined;
}

function photosForProject(projectId: string, result: unknown): ReferencePhoto[] {
  const values = record(result)?.['photos'];
  if (!Array.isArray(values)) return [];
  const seen = new Set<string>();
  const prefix = `/api/v1/projects/${encodeURIComponent(projectId)}/reference-photos/`;
  const photos: ReferencePhoto[] = [];
  for (const value of values) {
    const item = record(value);
    const photoId = item?.['photo_id'];
    const originalName = item?.['original_name'];
    const url = item?.['url'];
    if (typeof photoId !== 'string' || !photoId || /[\/?#]/.test(photoId)
      || typeof originalName !== 'string' || !originalName
      || url !== `${prefix}${encodeURIComponent(photoId)}` || seen.has(photoId)) continue;
    seen.add(photoId);
    photos.push({ photo_id: photoId, original_name: originalName, url });
  }
  return photos;
}

export function renderReferencePhotoGallery(input: ReferencePhotoGalleryInput): ReferencePhoto[] {
  const { document, projectId, gallery, compare, choices, preview } = input;
  if (!gallery || !compare || !choices || !preview) return [];
  gallery.replaceChildren();
  const photos = photosForProject(projectId, input.result);
  const previous = compare.dataset['projectId'] === projectId ? compare.dataset['photoId'] ?? '' : '';
  compare.dataset['projectId'] = projectId;
  choices.replaceChildren();
  compare.hidden = photos.length === 0;

  if (photos.length === 0) {
    compare.open = false;
    compare.dataset['photoId'] = '';
    preview.removeAttribute('src');
    input.bindAttribute(preview, 'alt', () => '');
  }

  const selectPhoto = (photo: ReferencePhoto): void => {
    compare.dataset['photoId'] = photo.photo_id;
    preview.src = photo.url;
    input.bindAttribute(preview, 'alt', () => input.translate('app.selectPhoto.reference.photo', { p1: photo.original_name }));
    for (const button of choices.children) {
      input.bindAttribute(button, 'aria-pressed', () => String((button as HTMLElement).dataset['photoId'] === photo.photo_id));
    }
    void input.loadPhotoAnnotationEditor(projectId, photo).catch(error => {
      input.setStatus(errorMessage(error) ?? input.translate(LOAD_FAILURE_KEY));
    });
  };

  photos.forEach((photo, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset['photoId'] = photo.photo_id;
    input.bindText(button, () => input.translate('copy.photo', { p1: index + 1 }));
    input.bindAttribute(button, 'title', () => photo.original_name);
    input.bindAttribute(button, 'aria-label', () => input.translate('copy.show.photo', {
      p1: index + 1,
      p2: photo.original_name,
    }));
    button.addEventListener('click', () => selectPhoto(photo));
    choices.append(button);
  });

  if (photos.length > 0) {
    selectPhoto(photos.find(photo => photo.photo_id === previous) ?? photos[0]!);
  }

  for (const photo of photos) {
    const figure = document.createElement('figure');
    figure.className = 'reference-photo-thumbnail';
    const image = document.createElement('img');
    image.src = photo.url;
    input.bindAttribute(image, 'alt', () => input.translate('app.selectPhoto.reference.photo', { p1: photo.original_name }));
    image.loading = 'lazy';
    image.className = 'reference-photo-thumbnail-image';
    const caption = document.createElement('figcaption');
    input.bindText(caption, () => photo.original_name);
    caption.className = 'reference-photo-thumbnail-caption';
    figure.append(image, caption);
    gallery.append(figure);
  }

  if (photos.length === 0) {
    const note = document.createElement('span');
    note.className = 'muted';
    input.bindText(note, () => input.translate('app.refreshReferencePhotos.no.photos.yet'));
    gallery.append(note);
  }
  return photos;
}
