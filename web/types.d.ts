export interface Scan2CADViewer {
  setPreview(data: any): void;
  setCadPreview(data: any): void;
  setProposalPreview(data: any): void;
  setUncertaintyPreview(data: any): void;
  setBoundaryPreview(data: any): void;
  setAxisGizmo(gizmo: any): void;
  clearAxisGizmo?(): void;
  clearProposalPreview?(): void;
  clear?(mode?: string): void;
  setFixtureComparison(comp: any): void;
  showFixtureComparison(visible: boolean): void;
  setSymmetryHeatmap(heatmap: any): void;
  clearSymmetryHeatmap(): void;
  setDeviationHeatmap(heatmap: any): void;
  setDeviationAvailable(available: boolean): void;
  clearDeviationHeatmap(): void;
  setGhostWireframe(wireframe: any): void;
  clearGhostWireframe(): void;
  setView(name: 'isometric' | 'top' | 'front' | 'right' | 'reset', smooth?: boolean): void;
  setDeviationTolerance(tolMm: number): void;
  startCadFeatureSelection(callback: (picked: any) => boolean): boolean;
  cancelCadFeatureSelection(): void;
  selectCadFeature(featureId: string): boolean;
  getFeatureScanSelectionCount(): number;
  startAreaSelection(mode: string, callback: (selected: any) => void, limit?: number): boolean;
  cancelAreaSelection(): void;
  setProtectedRegions(regions: any[]): void;
  setUnknownRegions(regions: any[]): void;
  setObservedOpenBoundaries?(boundaries: any[]): void;
  setGeometryEvidence(evidence: any): void;
  startPointSelection?(callback: any): any;
  startMultiPointSelection?(callback: any): any;
  cancelPointSelection(): void;
  displayedCount?: number;
  scanUnits?: string;
  scanSamplingResolution?: number;
  symmetryAxis?: any;
  [key: string]: any;
}

export interface DeviationHeatmap {
  points: [number, number, number][] | number[][];
  colors?: [number, number, number][] | any;
  groups: [number, number, number][][] | any;
  rawEntries?: { point: [number, number, number] | number[]; devMm: number; normalized?: number }[];
  totalCount?: number;
  maxDeviationMm?: number;
  units?: string;
}

declare global {
  interface HTMLElement {
    [key: string]: any;
  }
  interface Element {
    [key: string]: any;
  }
  interface EventTarget {
    [key: string]: any;
  }
  interface Event {
    [key: string]: any;
  }
  interface Error {
    [key: string]: any;
  }
  interface Window {
    scan2cadViewer?: Scan2CADViewer;
    Scan2CADDeviationHeatmap?: {
      parseDeviationPly(bytes: any): DeviationHeatmap;
      rebinDeviation(heatmap: any, toleranceMm: number): any;
    };
    Scan2CADCleaningUnits?: any;
    Scan2CADCameraProjection?: any;
    Scan2CADDownloadIntegrity?: any;
    Scan2CADErrorCopy?: any;
    Scan2CADSymmetryGizmo?: any;
    Scan2CADUnknownRegionGeometry?: any;
    Scan2CADViewerPicking?: any;
    Scan2CADViewerLifecycle?: any;
    Scan2CADCleaningSource?: any;
    Scan2CADSymmetryHeatmap?: any;
    state?: any;
    [key: string]: any;
  }
}
