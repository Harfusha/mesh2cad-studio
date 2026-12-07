export interface CandidateFeatureBinding {
  parameter_key: string;
  feature_id: string;
  source_kind: string;
  label: string;
}

export interface CandidateFeatureSelectionDependencies {
  startCadFeatureSelection(callback: (binding: CandidateFeatureBinding) => boolean): boolean | undefined;
  input(parameterKey: string): { focus(): void } | null;
  hasParameter(parameterKey: string): boolean;
  selectFeature(featureId: string): void;
  setStatus(render: () => string): void;
  translate(key: string, values?: { p1: string; p2: string; p3: string }): string;
  parameterLabel(parameterKey: string): string | undefined;
}

export function createCandidateFeatureSelectionAction(dependencies: CandidateFeatureSelectionDependencies): () => void {
  return () => {
    const started = dependencies.startCadFeatureSelection(binding => {
      const input = dependencies.input(binding.parameter_key);
      if (!input || !dependencies.hasParameter(binding.parameter_key)) return false;
      dependencies.selectFeature(binding.feature_id);
      dependencies.setStatus(() => dependencies.translate(
        "app.module.selected.edits.parameter.enter.a.value.and.confirm",
        {
          p1: binding.source_kind === "SCAN_POINT"
            ? dependencies.translate("app.module.scan.region.corresponding.to.the.feature")
            : dependencies.translate("copy.surface"),
          p2: binding.label,
          p3: dependencies.parameterLabel(binding.parameter_key) || binding.parameter_key,
        },
      ));
      input.focus();
      return false;
    });
    dependencies.setStatus(() => started
      ? dependencies.translate("app.module.click.a.parametric.cad.face.or.a.matching")
      : dependencies.translate("app.module.this.preview.has.no.verified.link.between.the"));
  };
}
