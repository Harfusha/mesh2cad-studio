export interface PhotoAnnotationImageInput {
  canvas: HTMLCanvasElement;
  createImage: () => HTMLImageElement;
  isCurrent: () => boolean;
  onLoaded: (image: HTMLImageElement) => void;
  onError: () => void;
  url: string;
}

export async function loadPhotoAnnotationImage(input: PhotoAnnotationImageInput): Promise<void> {
  const image = input.createImage();
  await new Promise<void>(resolve => {
    image.onload = () => {
      if (input.isCurrent()) {
        const scale = Math.min(1, 1200 / image.naturalWidth, 900 / image.naturalHeight);
        input.canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
        input.canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
        input.onLoaded(image);
      }
      resolve();
    };
    image.onerror = () => {
      if (input.isCurrent()) input.onError();
      resolve();
    };
    image.src = input.url;
  });
}
