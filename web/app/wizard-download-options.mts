interface DownloadArtifact {
  id: string;
  sha256: string | undefined;
}

export interface WizardDownloadOption {
  icon: string;
  title(): string;
  desc(): string;
  url: string;
  sha256: string | undefined;
  integrityRequired: boolean;
  filename: string;
  primary: boolean;
}

export interface WizardDownloadOptionsInput {
  projectId: string;
  candidateId: string;
  artifacts: unknown;
  openSurface: boolean;
  translate(key: string): string;
}

function readRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? value as Record<string, unknown> : {};
}

function readArtifact(value: unknown): DownloadArtifact | null {
  const record = readRecord(value);
  const id = record["id"];
  if (typeof id !== "string" || id.length === 0) return null;
  const sha256 = record["sha256"];
  return { id, sha256: typeof sha256 === "string" ? sha256 : undefined };
}

export function createWizardDownloadOptions(input: WizardDownloadOptionsInput): WizardDownloadOption[] {
  const artifacts = readRecord(input.artifacts);
  const step = readArtifact(artifacts["model.step"]);
  const stl = readArtifact(artifacts["model.stl"]);
  const heatmap = readArtifact(artifacts["deviation_heatmap.ply"]);
  const meshScript = readArtifact(artifacts["model.mesh.py"]);
  const candidateScript = readArtifact(artifacts["model.py"]);
  const script = meshScript ?? candidateScript;
  const translate = input.translate;
  const projectPath = `/api/v1/projects/${input.projectId}`;
  const candidatePath = `${projectPath}/cad/candidates/${input.candidateId}`;

  const items: WizardDownloadOption[] = [
    {
      icon: "STEP",
      title: () => input.openSurface ? translate("app.renderWizardDownloads.open.surface.step") : translate("workflow.downloadModelStep"),
      desc: () => input.openSurface
        ? translate("app.renderWizardDownloads.the.surface.is.not.a.closed.solid.missing")
        : translate("app.renderWizardDownloads.the.main.file.for.opening.and.editing.in"),
      url: step ? `${projectPath}/artifacts/${step.id}` : "",
      sha256: step?.sha256,
      integrityRequired: step !== null,
      filename: "model.step",
      primary: true,
    },
    {
      icon: "ZIP",
      title: () => translate("app.renderWizardDownloads.all.files.zip"),
      desc: () => translate("app.renderWizardDownloads.model.additional.exports.and.review.reports"),
      url: `${candidatePath}/bundle.zip`,
      sha256: undefined,
      integrityRequired: false,
      filename: `cad-model-${input.candidateId}.zip`,
      primary: false,
    },
    {
      icon: "STL",
      title: () => translate("app.renderWizardDownloads.stl.mesh.stl"),
      desc: () => translate("app.renderWizardDownloads.triangulated.model.export.check.resolution.and.geometry.before"),
      url: stl ? `${projectPath}/artifacts/${stl.id}` : "",
      sha256: stl?.sha256,
      integrityRequired: stl !== null,
      filename: "model.stl",
      primary: false,
    },
    {
      icon: "DXF",
      title: () => translate("app.renderWizardDownloads.2d.dxf.drawing.dxf"),
      desc: () => translate("app.renderWizardDownloads.2d.dxf.projection.check.scale.views.and.dimensions"),
      url: `${candidatePath}/dxf`,
      sha256: undefined,
      integrityRequired: false,
      filename: "model.dxf",
      primary: false,
    },
    {
      icon: "PLY",
      title: () => translate("copy.ply.deviation.map.ply"),
      desc: () => translate("app.renderWizardDownloads.engine.generated.difference.map.this.is.not.a"),
      url: heatmap ? `${projectPath}/artifacts/${heatmap.id}` : "",
      sha256: heatmap?.sha256,
      integrityRequired: heatmap !== null,
      filename: "deviation_heatmap.ply",
      primary: false,
    },
    {
      icon: "PY",
      title: () => meshScript ? translate("app.renderWizardDownloads.python.mesh.loader.py") : translate("copy.cadquery.script.py"),
      desc: () => meshScript
        ? translate("app.renderWizardDownloads.loads.the.tessellated.mesh.it.has.no.parametric")
        : input.openSurface
          ? translate("app.renderWizardDownloads.example.step.loader.for.cadquery.this.is.not")
          : translate("app.renderWizardDownloads.python.file.saved.with.this.candidate"),
      url: script ? `${projectPath}/artifacts/${script.id}` : "",
      sha256: script?.sha256,
      integrityRequired: script !== null,
      filename: meshScript ? "model.mesh.py" : "model.py",
      primary: false,
    },
  ];

  return items.filter(item => item.url.length > 0 && !(input.openSurface && item.icon === "DXF"));
}
