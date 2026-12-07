export {};

declare global {
  interface Window {
    jumpToWizardStep(step: number): void;
  }

  interface WindowEventMap {
    "scan2cad-heatmap-change": CustomEvent<{ mode: string }>;
  }
}
