export interface Scan2CADViewer {
  setPreview(data: unknown): void;
  setCadPreview(data: unknown): void;
  clearCadPreview(): void;
  setProposalPreview(data: unknown, description?: string | (() => string)): void;
  setUncertaintyPreview(data: unknown): void;
  setBoundaryPreview(data: unknown): void;
  setAxisGizmo(gizmo: Scan2CADAxisGizmoSpec, onMove?: (origin: [number, number, number]) => void): void;
  clearAxisGizmo(): void;
  clearProposalPreview(message?: string | (() => string)): void;
  clear(): void;
  setFixtureComparison(comp: unknown): void;
  showFixtureComparison(mode: string): boolean;
  setSymmetryHeatmap(heatmap: unknown): void;
  clearSymmetryHeatmap(): void;
  setDeviationHeatmap(heatmap: unknown): void;
  setDeviationAvailable(available: boolean): void;
  clearDeviationHeatmap(): void;
  setGhostWireframe(wireframe: Scan2CADGhostWireframeSpec): void;
  clearGhostWireframe(): void;
  setNbvOverlay(data: unknown): void;
  clearNbvOverlay(): void;
  setView(name: 'isometric' | 'top' | 'front' | 'right' | 'reset', smooth?: boolean): void;
  setDeviationTolerance(tolMm: number): void;
  startCadFeatureSelection(callback: (picked: unknown) => boolean): boolean;
  cancelCadFeatureSelection(): void;
  selectCadFeature(featureId: string): boolean;
  getFeatureScanSelectionCount(): number;
  startAreaSelection(mode: 'rectangle' | 'lasso', callback: (selected: Scan2CADPoint3[]) => void, limit?: number): boolean;
  cancelAreaSelection(): void;
  setProtectedRegions(regions: unknown): void;
  setUnknownRegions(regions: unknown): void;
  setObservedOpenBoundaries(boundaries: unknown): void;
  setGeometryEvidence(evidence: unknown): void;
  startPointSelection(callback: (point: Scan2CADPoint3) => boolean): boolean;
  startMultiPointSelection(callback: (point: Scan2CADPoint3) => boolean): boolean;
  cancelPointSelection(): void;
  displayedCount: number;
  cadCount: number;
  proposalCount: number;
  uncertaintyCount: number;
  unknownRegionCount: number;
  scanUnits: string;
  scanSamplingResolution: number | null;
  symmetryAxis: Scan2CADSymmetryAxisState | null;
}

export type Scan2CADPoint3 = [number, number, number];

export interface Scan2CADSymmetryAxisState {
  origin: Scan2CADPoint3;
  direction: Scan2CADPoint3;
  gizmo: 'line' | 'cross';
  directions: [Scan2CADPoint3, Scan2CADPoint3] | null;
}

export interface Scan2CADAxisGizmoSpec {
  origin: readonly [number, number, number];
  direction: readonly [number, number, number];
  gizmo: 'line' | 'cross';
  directions?: readonly [readonly [number, number, number], readonly [number, number, number]];
  label?: string;
  description?: string;
}

export type Scan2CADGhostWireframeSpec =
  | { type: 'lines' | 'LINES'; params: { segments?: readonly number[]; lines?: readonly number[] } }
  | { type: 'cylinder' | 'sleeve' | 'box'; params?: Readonly<Record<string, number>> };

export interface DeviationHeatmap {
  points: [number, number, number][];
  colors?: string[];
  groups: [number, number, number][][];
  rawEntries?: { point: [number, number, number]; devMm: number; normalized?: number }[];
  totalCount?: number;
  maxDeviationMm?: number;
  units?: string;
  activeToleranceMm?: number;
}

export interface CameraProjectionState {
  center: [number, number, number];
  extent: number;
  yaw: number;
  pitch: number;
  zoom: number;
  nearClip: number;
  farClip: number;
}

export interface CameraProjectionApi {
  createCamera(options?: Partial<CameraProjectionState>): CameraProjectionState;
  getViewportAspect(width: number, height: number): number;
  fitZoomForPointSets(pointSets: readonly (readonly [number, number, number][])[], camera: CameraProjectionState, width: number, height: number): number;
  transformWorldToView(point: [number, number, number], camera: CameraProjectionState): { x: number; y: number; z: number; distance: number; denom: number };
  projectPointToScreen(point: [number, number, number], camera: CameraProjectionState, width: number, height: number): [number, number, number];
  createProjector(camera: CameraProjectionState, width: number, height: number): (point: [number, number, number]) => [number, number, number];
  unprojectScreenRay(screenX: number, screenY: number, camera: CameraProjectionState, width: number, height: number): { origin: [number, number, number]; direction: [number, number, number]; focalDistance: number };
  circleScreenAspectRatio(center: [number, number, number], radius: number, camera: CameraProjectionState, width: number, height: number): number;
}

declare global {
  interface ViewerFitOptions {
    layerVisibility: Record<'scan' | 'cad' | 'proposal' | 'uncertainty' | 'unknown', boolean>;
    points: readonly ViewerPickingPoint3[];
    cadMeshVertices: readonly ViewerPickingPoint3[];
    cadPoints: readonly ViewerPickingPoint3[];
    proposalPoints: readonly ViewerPickingPoint3[];
    uncertaintyPoints: readonly ViewerPickingPoint3[];
    unknownRegions: readonly unknown[];
    observedOpenBoundaries: readonly unknown[];
    camera: CameraProjectionState;
    canvas: Pick<HTMLCanvasElement, 'clientWidth' | 'clientHeight'>;
    targetYaw?: number;
    targetPitch?: number;
    pointSets?: readonly (readonly ViewerPickingPoint3[])[];
  }
  interface ViewerFitApi {
    fitVisibleGeometryZoom(options: ViewerFitOptions): number;
  }
  interface CleaningRegionStroke {
    center: [number, number, number];
    radius: number;
    [field: string]: unknown;
  }
  interface CleaningRegionState {
    remove: CleaningRegionStroke[];
    keep: CleaningRegionStroke[];
  }
  type NbvPoint3 = [number, number, number];
  interface NbvArrowGeometry {
    shaft: [NbvPoint3, NbvPoint3];
    head: [[NbvPoint3, NbvPoint3], [NbvPoint3, NbvPoint3], [NbvPoint3, NbvPoint3]];
    target: NbvPoint3;
  }
  type ViewerPickingPoint3 = [number, number, number];
  type ViewerPickingTriangle = [ViewerPickingPoint3, ViewerPickingPoint3, ViewerPickingPoint3];
  type ViewerProjectedPoint = [number, number, number];
  type UnknownRegionPoint3 = [number, number, number];
  type UnknownRegionSegment3 = [UnknownRegionPoint3, UnknownRegionPoint3];
  interface ViewerTriangleHit {
    point: ViewerPickingPoint3;
    depth: number;
    face_index: number;
    is_front_facing: boolean;
  }
  interface ViewerTriangleOptions {
    preferFrontFacing?: boolean;
    frontFacingOnly?: boolean;
  }
  type ViewerAxisGizmoState = {
    origin: ViewerPickingPoint3;
    direction: ViewerPickingPoint3;
    gizmo: 'line' | 'cross';
    directions: [ViewerPickingPoint3, ViewerPickingPoint3] | null;
  };
  interface ViewerGeometryEvidence {
    schema_version: 1;
    observed_regions: { triangle_count?: number; point_count?: number }[];
    inferred_regions: unknown[];
    unknown_regions: unknown[];
    completed_regions: unknown[];
  }
  interface PreparedScanPreview {
    points: ViewerPickingPoint3[];
    bounds: { min: ViewerPickingPoint3; max: ViewerPickingPoint3; extents: ViewerPickingPoint3 };
    units: string;
    sourceKind: string;
    samplingResolution: number | null;
    frameId: string | null;
    totalSamples: number;
    representation: string | null;
    originWorkflow: string | null;
    badge: 'sampled' | 'original' | 'merged' | 'sampled-k';
    openBoundaryPoints: unknown[] | null;
  }
  interface PreparedCadPreview {
    hasMesh: boolean;
    points: ViewerPickingPoint3[];
    vertices: ViewerPickingPoint3[];
    faces: [number, number, number][];
    triangles: [ViewerPickingPoint3, ViewerPickingPoint3, ViewerPickingPoint3][];
    faceBindings: (({ feature_id: string; parameter_key: string; label: string }) | null)[];
    units: string;
    frameId: string | null;
    sourceKind: string;
    samplingResolution: number | null;
    bounds: { min: ViewerPickingPoint3; max: ViewerPickingPoint3 } | null;
  }
  interface Window {
    AudioContext?: typeof AudioContext;
    ResizeObserver?: typeof ResizeObserver;
    scan2cadViewer?: Scan2CADViewer;
    Scan2CADViewerAxisGizmo: {
      create(dependencies: {
        hasSymmetryHeatmap(): boolean;
        clearSymmetryHeatmap(): void;
        setAxisGizmo(axis: ViewerAxisGizmoState): void;
        getAxisGizmo(): ViewerAxisGizmoState | null;
        setAxisOrigin(origin: ViewerPickingPoint3): void;
        getCamera(): { extent: number; yaw: number; pitch: number };
        getViewport(): { width: number; height: number };
        projectDepth(origin: ViewerPickingPoint3): number;
        getLayerVisible(): boolean;
        hasGeometry(): boolean;
        getExtent(): number;
        buildSegments(origin: ViewerPickingPoint3, direction: ViewerPickingPoint3, gizmo: 'line' | 'cross', radius: number, directions: [ViewerPickingPoint3, ViewerPickingPoint3] | null): [ViewerPickingPoint3, ViewerPickingPoint3][];
        projectToCanvas(point: ViewerPickingPoint3, width: number, height: number): [number, number];
        createSvgLine(): Element;
        axisHandle: Element | null;
        axisOverlay: Element | null;
        axisSegments: Element;
        localizedError(message: () => string): Error;
        translate(key: string): string;
        bindAttribute(element: Element | null, name: string, keyOrRender: string | (() => string), params?: unknown): unknown;
        draw(): void;
      }): { set(data: unknown, onMove: unknown): void; clear(): void; render(): void };
    };
    Scan2CADViewerCaliperOverlay: {
      create(dependencies: {
        overlay: SVGSVGElement | null;
        getViewport(): { width: number; height: number };
        isActive(): boolean;
        getPoints(): readonly { point: ViewerPickingPoint3 }[];
        getMeasurement(): { p1: ViewerPickingPoint3; p2: ViewerPickingPoint3; distance: number } | null;
        project(point: ViewerPickingPoint3, width: number, height: number): [number, number];
        createElement(name: 'circle' | 'line' | 'rect' | 'text'): SVGElement;
        bindText(element: Element | null, render: () => string): unknown;
        translate(key: string): string;
      }): { render(): void };
    };
    Scan2CADViewerTriadOverlay: {
      create(dependencies: {
        overlay: SVGSVGElement | null;
        getViewport(): { width: number; height: number };
        getOrientation(): { yaw: number; pitch: number };
        createElement(name: 'circle' | 'line' | 'text'): SVGElement;
        bindText(element: Element | null, render: () => string): unknown;
      }): { render(): void };
    };
    Scan2CADViewerProtectedRegions: {
      create(dependencies: {
        overlay: SVGSVGElement | null;
        getLayerVisible(): boolean;
        hasPoints(): boolean;
        getRegions(): readonly { rings: readonly (readonly ViewerPickingPoint3[])[] }[];
        setRegions(regions: { rings: readonly (readonly ViewerPickingPoint3[])[] }[]): void;
        getViewport(): { width: number; height: number };
        createProjector(width: number, height: number): ((point: ViewerPickingPoint3) => ViewerProjectedPoint) | null;
        project(point: ViewerPickingPoint3, width: number, height: number): ViewerProjectedPoint;
        createElement(): SVGPolylineElement;
        localizedError(message: () => string): Error;
        translate(key: string): string;
        draw(): void;
      }): { render(): void; set(value: unknown): void };
    };
    Scan2CADViewerUnknownRegions: {
      create(dependencies: {
        overlay: SVGSVGElement | null;
        coverageDetails: HTMLElement | null;
        coverageCounts: HTMLElement | null;
        coverageNote: HTMLElement | null;
        getLayerVisible(): boolean;
        getUnknownRegionCount(): number;
        getUnknownRegions(): readonly unknown[];
        getObservedOpenBoundaries(): readonly { edge_count: number }[];
        getEvidence(): ViewerGeometryEvidence | null;
        hasGeometry(): boolean;
        getViewport(): { width: number; height: number };
        boxEdges(region: unknown): UnknownRegionSegment3[];
        project(point: ViewerPickingPoint3, width: number, height: number): readonly [number, number, number];
        createElement(name: 'g' | 'title' | 'line'): SVGElement;
        bindText(element: Element, message: string | (() => string)): void;
        translate(key: string, values?: Record<string, number | string>): string;
      }): { render(): void };
    };
    Scan2CADViewerFeatureSelection: {
      create(dependencies: {
        getData(): {
          points: ViewerPickingPoint3[];
          triangles: ViewerPickingTriangle[];
          bindings: ((Record<string, unknown> & { feature_id?: string }) | null)[];
          scanFrameId: string | null;
          cadFrameId: string | null;
          scanUnits: string;
          cadUnits: string;
          scanSamplingResolution: number | null;
          cadSamplingResolution: number | null;
        };
        setSelection(featureId: string): void;
        setFeatureScanPoints(points: ViewerPickingPoint3[]): void;
        pickFeaturePoints(candidates: ViewerPickingPoint3[], tolerance: number, featureId: string): ViewerPickingPoint3[];
        draw(): void;
      }): { select(featureId: unknown): boolean };
    };
    Scan2CADViewerScanPreview: { prepare(value: unknown): PreparedScanPreview };
    Scan2CADViewerCadPreview: { prepare(value: unknown): PreparedCadPreview };
    Scan2CADViewerFixtureComparison: {
      create(dependencies: {
        getScanPoints(): [number, number, number][];
        getProposalPoints(): [number, number, number][];
        getUncertaintyPoints(): [number, number, number][];
        setScanPoints(points: [number, number, number][]): void;
        setProposalPoints(points: [number, number, number][]): void;
        setUncertaintyPoints(points: [number, number, number][]): void;
        clearSelection(): void;
        uploadBuffers(): void;
        statusElement: Element | null;
        localizedError(message: () => string): Error;
        translate(key: string, values?: Record<string, string | number>): string;
        bindText(element: Element | null, render: () => string): unknown;
        draw(): void;
      }): {
        set(data: unknown): void;
        show(mode: unknown): boolean;
        clear(): void;
        has(): boolean;
      };
    };
    Scan2CADViewerSymmetryController: {
      create(dependencies: {
        modeSelect: HTMLSelectElement | null;
        legend: HTMLElement | null;
        getPoints(): [number, number, number][];
        getUnits(): string;
        getSamplingResolution(): number | null;
        setHeatmap(value: { groups: [number, number, number][][]; result: {
          mode: 'MIRROR_PLANE' | 'MIRROR_CROSS' | 'ROTATIONAL_AXIS';
          deviationMm: (number | null)[];
          measuredCount: number;
          unknownCount: number;
          legend: { unit: 'mm'; minMm: number | null; maxMm: number | null };
        } } | null): void;
        setEnabled(value: boolean): void;
        build(points: [number, number, number][], options: unknown): unknown;
        localizedError(message: () => string): Error;
        translate(key: string, values?: Record<string, string | number>): string;
        bindText(element: Element | null, render: () => string): unknown;
        draw(): void;
      }): { set(options: unknown): void; clear(): void };
    };
    Scan2CADViewerDeviationController: {
      create(dependencies: {
        modeSelect: HTMLSelectElement | null;
        legend: HTMLElement | null;
        getHeatmap(): DeviationHeatmap | null;
        setHeatmap(value: DeviationHeatmap | null): void;
        setSymmetryEnabled(value: boolean): void;
        localizedError(message: () => string): Error;
        translate(key: string, values?: Record<string, string | number>): string;
        bindText(element: Element | null, render: () => string): unknown;
        draw(): void;
        rebin(value: DeviationHeatmap, toleranceMm: number): unknown;
      }): {
        set(data: unknown): void;
        clear(): void;
        setAvailable(available: boolean): void;
        setTolerance(toleranceMm: number): void;
        renderLegend(): void;
      };
    };
    Scan2CADGhostWireframe?: {
      buildGhostWireframe(type: string, params: unknown): number[];
    };
    Scan2CADViewerEvidence: {
      createPreviewController(dependencies: {
        status: Element | null;
        setProposalPoints(points: [number, number, number][]): void;
        setUncertaintyPoints(points: [number, number, number][]): void;
        bindText(element: Element | null, render: () => string): void;
        translate(key: string, values?: Record<string, string | number>): string;
        localizedError(message: () => string): Error;
        draw(): void;
      }): {
        setProposalPreview(value: unknown, description?: string | (() => string) | null): void;
        setUncertaintyPreview(value: unknown): void;
        setBoundaryPreview(value: unknown): void;
      };
    };
    Scan2CADDeviationHeatmap: {
      parseDeviationPly(bytes: Uint8Array): DeviationHeatmap;
      rebinDeviation(heatmap: DeviationHeatmap | null | undefined, toleranceMm: number): DeviationHeatmap | null | undefined;
      packHeatmapPoints(points: unknown): Float32Array;
    };
    Scan2CADCleaningUnits?: {
      coordinateUnitLabel(coordinateSpace: string | null | undefined): string;
      formatInputValue(value: unknown, digits?: number): string;
      formatCaliperResult(distance: number, deltas: readonly [number, number, number], units: string): string;
      boundaryPointsForPreview(points: unknown, previewUnits: string, scale: number): [number, number, number][];
    };
    Scan2CADI18n?: {
      t(key: string, values?: Record<string, string | number>): string;
      localizedError(
        keyOrRender: string | (() => string),
        params?: Record<string, string | number | null | undefined> | (() => Record<string, string | number | null | undefined>),
      ): Error;
      getLocale(): 'en' | 'cs';
      getIntlLocale(): 'cs-CZ' | 'en-GB';
      setLocale(locale: string): 'en' | 'cs';
      onLocaleChange(listener: (locale: 'en' | 'cs') => void): () => boolean;
      addMessages(additions: Partial<Record<'en' | 'cs', Record<string, string>>> | null | undefined): void;
      catalogs: Record<'en' | 'cs', Record<string, string>>;
      bindText(element: Element | null, keyOrRender: string | (() => string), params?: unknown): Element | null;
      appendText(element: Element | null, keyOrRender: string | (() => string), params?: unknown): Element | null;
      bindAttribute(element: Element | null, attribute: string, keyOrRender: string | (() => string), params?: unknown): Element | null;
      bindMarkup(element: Element | null, render: () => string): Element | null;
      translatedOption(keyOrRender: string | (() => string), value: string, defaultSelected?: boolean, selected?: boolean): HTMLOptionElement;
      applyTranslations(documentOrElement?: Document | Element | null): void;
      setupLocalization(document?: Document | null, window?: Window): void;
      number(value: number, options?: Intl.NumberFormatOptions): string;
      date(value: Date | number, options?: Intl.DateTimeFormatOptions): string;
      createI18n(options?: {
        messages?: Partial<Record<'en' | 'cs', Record<string, string>>>;
        storage?: Pick<Storage, 'getItem' | 'setItem'> | null;
        document?: Document | null;
      }): Scan2CADI18nInstance;
      readonly STORAGE_KEY: string;
      readonly supportedLocales: readonly ('en' | 'cs')[];
    };
    Scan2CADNbvOverlay?: {
      computeNbvArrowGeometry(data: unknown): NbvArrowGeometry;
      buildNbvLineSegments(data: unknown): number[];
      formatNbvGuidance(data: unknown): string;
      uncertaintyToRgb(uncertainty: unknown): [number, number, number];
      renderNbvInViewer(viewer: unknown, data: unknown): boolean;
      clearNbvInViewer(viewer: unknown): boolean;
    };
    Scan2CADCameraProjection?: CameraProjectionApi;
    Scan2CADDownloadIntegrity?: {
      verifyArtifactDigest(bytes: BufferSource, expectedSha256: unknown, subtleCrypto?: SubtleCrypto | null): Promise<string>;
    };
    Scan2CADErrorCopy?: {
      friendlyErrorMessage(error: unknown): string;
      cleaningConfirmationOutcome(result: unknown): { valid: boolean; readonly message: string };
      cleaningScoreLabel(score: unknown): string;
      fixtureMeshReviewLabel(review: unknown): string;
      metrologyStatusLabel(metrology: unknown): string;
      candidateResultCopy(candidate: unknown): { state: 'candidate' | 'open_surface'; readonly title: string; readonly description: string };
      candidateSourceAssetId(candidate: unknown, projectAssets?: unknown): string;
      isCompilerCandidate(candidate: unknown): boolean;
      savedCandidateValidation(candidate: unknown): Record<string, unknown> | null;
      mergeCandidateValidation(storedValidation: unknown, verifiedValidation: unknown): Record<string, unknown>;
      candidateCannotConfirmReason(candidate: unknown): string;
      scaleContextHelp(): string;
      openSurfaceExplanation(): string;
    };
    Scan2CADSymmetryGizmo: {
      buildAxisGizmoSegments(origin: unknown, direction: unknown, gizmo: string, radius: number, directions?: unknown): [
        [number, number, number],
        [number, number, number],
      ][];
    };
    Scan2CADUnknownRegionGeometry: {
      boxEdges(region: unknown): UnknownRegionSegment3[];
      candidateUnknownRegions(document: unknown): unknown[];
      candidateObservedOpenBoundaries(document: unknown): unknown[];
    };
    Scan2CADViewerFit: ViewerFitApi;
    Scan2CADViewerPicking: {
      validatePointCloud(points: unknown, maxPoints?: number): ViewerPickingPoint3[];
      pickProjectedPoint<T>(points: T[], project: (point: T) => ViewerProjectedPoint, x: number, y: number, radius: number): T | null;
      pickProjectedTriangles(triangles: ViewerPickingTriangle[], project: (point: ViewerPickingPoint3) => ViewerProjectedPoint, x: number, y: number, options?: ViewerTriangleOptions): ViewerTriangleHit | null;
      pickProjectedBoundTriangle(triangles: ViewerPickingTriangle[], bindings: ((Record<string, unknown> & { feature_id?: string }) | null)[], project: (point: ViewerPickingPoint3) => ViewerProjectedPoint, x: number, y: number, options?: ViewerTriangleOptions): (ViewerTriangleHit & { binding: Record<string, unknown> & { feature_id?: string } }) | null;
      pickProjectedFeaturePoints(points: ViewerPickingPoint3[], triangles: ViewerPickingTriangle[], bindings: ((Record<string, unknown> & { feature_id?: string }) | null)[], project: (point: ViewerPickingPoint3) => ViewerProjectedPoint, maxDistance: number, featureId: string, staticProjection?: boolean): ViewerPickingPoint3[];
      pickProjectedPointsInPolygon(points: ViewerPickingPoint3[], project: (point: ViewerPickingPoint3) => ViewerProjectedPoint, polygon: [number, number][], limit?: number, cellSize?: number, staticScreen?: boolean): ViewerPickingPoint3[];
    };
    Scan2CADViewerLayers?: {
      choosePreviewMode(mode: unknown, scanAvailable: boolean, modelAvailable: boolean): { scan: boolean; cad: boolean } | null;
      syncLayerControls(options: {
        availability: Record<'scan' | 'cad' | 'proposal' | 'uncertainty' | 'unknown' | 'protected' | 'axis', boolean>;
        visibility: Record<'scan' | 'cad' | 'proposal' | 'uncertainty' | 'unknown' | 'protected' | 'axis', boolean>;
        layerControls: readonly HTMLInputElement[];
        previewModeControls: readonly HTMLButtonElement[];
        fitViewButton: HTMLButtonElement | null;
        caliperButton: HTMLButtonElement | null;
        caliperMode: boolean;
        disableCaliperMode(): void;
        translate(key: string): string;
      }): void;
    };
    Scan2CADViewerLifecycle?: {
      attachViewerLifecycle(
        canvas: HTMLCanvasElement,
        redraw: () => void,
        onContextLost?: (() => void) | null,
        onContextRestored?: (() => void) | null,
        windowObject?: Window,
      ): () => void;
    };
    Scan2CadCleaningSource?: { isOriginalRawAsset(asset: unknown): boolean };
    Scan2CADCleaningHistory?: {
      createHistory(limit?: number): {
        push(regions: CleaningRegionState, assetId: string): void;
        undo(assetId: string): CleaningRegionState | null;
        canUndo(assetId: string): boolean;
        clearAsset(assetId: string): void;
        clear(): void;
      };
      createAssetStateStore(limit?: number): {
        save(assetId: string, regions: CleaningRegionState): void;
        load(assetId: string): CleaningRegionState;
        push(regions: CleaningRegionState, assetId: string): void;
        undo(assetId: string): CleaningRegionState | null;
        canUndo(assetId: string): boolean;
        clear(): void;
      };
    };
    Scan2CADSymmetryHeatmap: {
      buildSymmetryHeatmap(points: unknown, options: unknown): {
        mode: 'MIRROR_PLANE' | 'MIRROR_CROSS' | 'ROTATIONAL_AXIS';
        deviationMm: (number | null)[];
        measuredCount: number;
        unknownCount: number;
        legend: { unit: 'mm'; minMm: number | null; maxMm: number | null };
      };
    };
  }
}

export interface Scan2CADI18nInstance {
  t(key: string, values?: Record<string, string | number>): string;
  localizedError(
    keyOrRender: string | (() => string),
    params?: Record<string, string | number | null | undefined> | (() => Record<string, string | number | null | undefined>),
  ): Error;
  getLocale(): 'en' | 'cs';
  getIntlLocale(): 'cs-CZ' | 'en-GB';
  setLocale(locale: string): 'en' | 'cs';
  onLocaleChange(listener: (locale: 'en' | 'cs') => void): () => boolean;
  addMessages(additions: Partial<Record<'en' | 'cs', Record<string, string>>> | null | undefined): void;
  catalogs: Record<'en' | 'cs', Record<string, string>>;
  bindText(element: Element | null, keyOrRender: string | (() => string), params?: unknown): Element | null;
  appendText(element: Element | null, keyOrRender: string | (() => string), params?: unknown): Element | null;
  bindAttribute(element: Element | null, attribute: string, keyOrRender: string | (() => string), params?: unknown): Element | null;
  bindMarkup(element: Element | null, render: () => string): Element | null;
  translatedOption(keyOrRender: string | (() => string), value: string, defaultSelected?: boolean, selected?: boolean): HTMLOptionElement;
  applyTranslations(documentOrElement?: Document | Element | null): void;
  setupLocalization(document?: Document | null, window?: Window): void;
  number(value: number, options?: Intl.NumberFormatOptions): string;
  date(value: Date | number, options?: Intl.DateTimeFormatOptions): string;
}
