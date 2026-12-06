interface DraftDocument {
  family: string;
  parameters: Record<string, unknown>;
}

export interface DraftRendererDependencies {
  document: Pick<Document, "createElement">;
  proposal: HTMLElement;
  params: HTMLElement;
  confirmation: HTMLInputElement;
  confirmationLabel: Element;
  labels: Readonly<Record<string, string>>;
  bindText(element: Element, render: () => string): unknown;
  translate(key: string): string;
  usesStoredProposalIr(family: string): boolean;
  parameterKeys(family: string): readonly string[];
  updateControls(): void;
}

const confirmationCopyKeys: Readonly<Record<string, string>> = {
  COAXIAL_THROUGH_BORE_SLEEVE: "app.renderDraft.i.confirm.the.coaxial.sleeve.through.hole.axis",
  ANGLE_BRACKET_L: "app.renderDraft.i.confirm.the.l.bracket.arm.holes.and",
  GENERAL_ARBITRARY: "app.renderDraft.i.confirm.the.general.solid.proposal.and.its",
  ORGANIC_SPLINE_PROFILE: "app.renderDraft.i.confirm.the.organic.spline.profile.and.adjusted",
  STEPPED_ROTARY_SHAFT: "app.renderDraft.i.confirm.the.proposed.stepped.rotary.shaft",
  CIRCULAR_FLANGE_BOLT_CIRCLE: "app.renderDraft.i.confirm.the.proposed.flange.and.hole.pattern",
  SWEPT_PIPE_ELBOW: "app.renderDraft.i.confirm.the.proposed.elbow.including.its.bend",
};

function parseDraft(value: unknown): DraftDocument {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new TypeError("Invalid draft document.");
  }
  const draft = value as Record<string, unknown>;
  const parameters = draft["parameters"];
  if (typeof draft["family"] !== "string" || typeof parameters !== "object"
    || parameters === null || Array.isArray(parameters)) {
    throw new TypeError("Invalid draft document.");
  }
  return { family: draft["family"], parameters: parameters as Record<string, unknown> };
}

export function renderDraft(dependencies: DraftRendererDependencies, value: unknown): void {
  const draft = parseDraft(value);
  dependencies.bindText(dependencies.proposal, () => JSON.stringify(draft, null, 2) ?? "");
  dependencies.params.replaceChildren();
  const confirmationKey = confirmationCopyKeys[draft.family]
    ?? "app.renderDraft.i.confirm.the.plate.with.four.through.holes";
  dependencies.bindText(dependencies.confirmationLabel, () => dependencies.translate(confirmationKey));

  if (dependencies.usesStoredProposalIr(draft.family)) {
    const note = dependencies.document.createElement("p");
    note.className = "muted";
    dependencies.bindText(note, () => dependencies.translate("app.renderDraft.cad.will.be.built.from.the.exact.saved"));
    const summary = dependencies.document.createElement("pre");
    dependencies.bindText(summary, () => JSON.stringify(draft.parameters, null, 2) ?? "");
    dependencies.params.append(note, summary);
  }

  const keys = dependencies.usesStoredProposalIr(draft.family) ? [] : dependencies.parameterKeys(draft.family);
  for (const key of keys) {
    const label = dependencies.document.createElement("label");
    dependencies.bindText(label, () => dependencies.labels[key] || key);
    const input = dependencies.document.createElement("input");
    input.id = `value-${key}`;
    input.type = "number";
    input.step = "any";
    input.min = "0.000001";
    input.value = String(draft.parameters[key]);
    label.append(input);
    dependencies.params.append(label);
  }

  dependencies.confirmation.checked = false;
  dependencies.updateControls();
}
