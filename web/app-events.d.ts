export {};

declare global {
  interface WindowEventMap {
    "scan2cad-heatmap-change": CustomEvent<{ mode: string }>;
  }
}
