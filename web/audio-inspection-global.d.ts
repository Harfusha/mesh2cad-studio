interface Window {
  Scan2CADAuditoryInspection?: {
    start(): boolean;
    stop(): void;
    isActive(): boolean;
    toggle(): boolean;
    updateDeviation(deviationMm: number | null | undefined, toleranceMm: number | null | undefined): void;
  };
}
