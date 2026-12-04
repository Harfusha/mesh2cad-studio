(() => {
  function fitVisibleGeometryZoom(options: ViewerFitOptions): number {
    const {
      layerVisibility,
      points,
      cadMeshVertices,
      cadPoints,
      proposalPoints,
      uncertaintyPoints,
      unknownRegions,
      observedOpenBoundaries,
      camera,
      canvas,
      targetYaw = camera.yaw,
      targetPitch = camera.pitch,
      pointSets: explicitPointSets,
    } = options;
    const pointSets = explicitPointSets ?? [
      ...(layerVisibility.scan ? [points] : []),
      ...(layerVisibility.cad ? [cadMeshVertices.length ? cadMeshVertices : cadPoints] : []),
      ...(layerVisibility.proposal ? [proposalPoints] : []),
      ...(layerVisibility.uncertainty ? [uncertaintyPoints] : []),
      ...(layerVisibility.unknown
        ? [...unknownRegions, ...observedOpenBoundaries].map(region =>
          window.Scan2CADUnknownRegionGeometry!.boxEdges(region).flatMap(([start, end]) => [start, end]),
        )
        : []),
    ];
    return window.Scan2CADCameraProjection?.fitZoomForPointSets(
      pointSets,
      { ...camera, yaw: targetYaw, pitch: targetPitch },
      canvas.clientWidth,
      canvas.clientHeight,
    ) || 1;
  }

  window.Scan2CADViewerFit = { fitVisibleGeometryZoom };
})();
