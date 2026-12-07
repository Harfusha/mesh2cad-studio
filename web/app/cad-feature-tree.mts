interface CandidateFeature {
  id: string;
  operation: string;
}

interface Candidate {
  candidate_id: string;
  cad_ir?: {
    features?: CandidateFeature[] | null;
    parameters?: Record<string, unknown> | null;
  } | null;
}

interface FaceBinding {
  feature_id: string;
  parameter_key: string;
}

interface Dependencies {
  document: Pick<Document, "createElement">;
  tree: HTMLElement | null;
  status: HTMLElement | null;
  candidate: unknown;
  candidateId: string;
  preview: unknown;
  labels: Readonly<Record<string, string>>;
  editableParameterKeys: ReadonlySet<string>;
  bindText(element: Element, render: () => string): void;
  translate(key: string, values?: Record<string, string>): string;
  viewer(): { selectCadFeature?(featureId: string): unknown } | null;
  parameterInput(key: string): HTMLElement | null;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function candidate(value: unknown): Candidate | null {
  const source = record(value);
  if (!source || typeof source["candidate_id"] !== "string") return null;
  const cadIr = record(source["cad_ir"]);
  const sourceFeatures = cadIr?.["features"];
  const features = Array.isArray(sourceFeatures)
    ? sourceFeatures.flatMap(item => {
      const feature = record(item);
      return feature && typeof feature["id"] === "string" && typeof feature["operation"] === "string"
        ? [{ id: feature["id"], operation: feature["operation"] }]
        : [];
    })
    : null;
  const parameters = record(cadIr?.["parameters"]);
  return {
    candidate_id: source["candidate_id"],
    ...(cadIr ? { cad_ir: { ...(features ? { features } : {}), ...(parameters ? { parameters } : {}) } } : {}),
  };
}

function faceBindings(value: unknown): FaceBinding[] | null {
  const source = record(value);
  const sourceBindings = source?.["display_face_bindings"];
  if (!Array.isArray(sourceBindings)) return null;
  return sourceBindings.flatMap(item => {
    const binding = record(item);
    return binding && typeof binding["feature_id"] === "string" && binding["feature_id"].length > 0
      && typeof binding["parameter_key"] === "string" && binding["parameter_key"].length > 0
      ? [{ feature_id: binding["feature_id"], parameter_key: binding["parameter_key"] }]
      : [];
  });
}

export function renderCadFeatureTree(dependencies: Dependencies): boolean {
  const tree = dependencies.tree;
  if (!tree) return false;
  tree.replaceChildren();
  const selectedCandidate = candidate(dependencies.candidate);
  const displayBindings = faceBindings(dependencies.preview);
  if (!selectedCandidate || selectedCandidate.candidate_id !== dependencies.candidateId || !displayBindings) {
    tree.hidden = true;
    return false;
  }

  const features = new Map((selectedCandidate.cad_ir?.features ?? []).map(feature => [feature.id, feature]));
  const parameters = selectedCandidate.cad_ir?.parameters;
  const bindings = new Map<string, FaceBinding>();
  for (const binding of displayBindings) {
    if (parameters?.[binding.parameter_key] && features.has(binding.feature_id)
      && dependencies.editableParameterKeys.has(binding.parameter_key)) {
      bindings.set(binding.feature_id, binding);
    }
  }

  for (const [featureId, binding] of bindings) {
    const feature = features.get(featureId);
    if (!feature) continue;
    const item = dependencies.document.createElement("li");
    const button = dependencies.document.createElement("button");
    button.type = "button";
    button.dataset["featureId"] = featureId;
    button.setAttribute("aria-pressed", "false");
    dependencies.bindText(button, () => `${feature.operation} · ${featureId} · ${dependencies.labels[binding.parameter_key] || binding.parameter_key}`);
    button.onclick = () => {
      dependencies.viewer()?.selectCadFeature?.(featureId);
      tree.querySelectorAll<HTMLButtonElement>("button[data-feature-id]").forEach(node => {
        node.setAttribute("aria-pressed", String(node === button));
      });
      if (dependencies.status) {
        dependencies.bindText(dependencies.status, () => dependencies.translate(
          "app.renderCadFeatureTree.feature.highlighted.in.cad.nearby.scan.points.are",
          { p1: featureId },
        ));
      }
      dependencies.parameterInput(binding.parameter_key)?.focus();
    };
    item.append(button);
    tree.append(item);
  }
  tree.hidden = bindings.size === 0;
  return bindings.size > 0;
}
