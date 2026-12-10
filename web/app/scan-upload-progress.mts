type ProgressElement = Pick<HTMLElement, "hidden" | "dataset">;

export function createScanUploadProgress(element: () => ProgressElement | null) {
  return {
    generation(): string | undefined {
      return element()?.dataset["uploadGeneration"];
    },
    show(generation: string | number): void {
      const progress = element();
      if (!progress) return;
      progress.dataset["uploadGeneration"] = String(generation);
      progress.hidden = false;
    },
    clear(generation: string | number): void {
      const progress = element();
      if (!progress || progress.dataset["uploadGeneration"] !== String(generation)) return;
      progress.hidden = true;
      delete progress.dataset["uploadGeneration"];
    },
  };
}
