import type { LocalizedCopilotText } from "./localized-copilot-message.mjs";

export interface CopilotChangePreview {
  proposal_id: string;
  proposal_sha256: string;
  proposal_revision: number;
  candidate_id: string;
  diff?: Record<string, { before: unknown; after: unknown }>;
  warnings?: unknown[];
}

export interface PendingCopilotChange {
  projectId: string;
  proposalId: string;
  proposalSha256: string;
  proposalRevision: number;
  candidateId: string;
  intent: string | null;
  stale?: boolean;
  rebaseReady?: boolean;
  rebaseCandidateId?: string | null;
}

export interface CopilotChangePreviewDependencies {
  document: Pick<Document, "createElement">;
  element(id: string): HTMLElement | null;
  bindText(target: Element | null, render: LocalizedCopilotText): Element | null;
  translate(key: string, values?: { p1: string }): string;
  formatValue(value: unknown): string | undefined;
  currentProjectId(): string | null;
  setPending(proposal: PendingCopilotChange): void;
}

export function createCopilotChangePreviewRenderer(
  dependencies: CopilotChangePreviewDependencies,
): (preview: CopilotChangePreview, intent: string | null) => void {
  return (preview, intent) => {
    const projectId = dependencies.currentProjectId();
    if (!projectId) return;
    const review = dependencies.element("copilot-change-review");
    const diffList = dependencies.element("copilot-change-diff");
    if (!review || !diffList) return;

    dependencies.bindText(
      dependencies.element("copilot-change-title"),
      () => dependencies.translate("app.showCopilotChangePreview.parameter.change.proposal"),
    );
    dependencies.bindText(
      dependencies.element("copilot-change-summary"),
      () => intent || dependencies.translate("app.showCopilotChangePreview.review.the.changed.parameters.before.creating.a.candidate"),
    );
    diffList.replaceChildren();
    for (const [name, change] of Object.entries(preview.diff ?? {})) {
      const item = dependencies.document.createElement("li");
      dependencies.bindText(
        item,
        () => `${name}: ${dependencies.formatValue(change.before)} → ${dependencies.formatValue(change.after)}`,
      );
      diffList.appendChild(item);
    }

    const warnings = Array.isArray(preview.warnings) ? preview.warnings : [];
    dependencies.bindText(
      dependencies.element("copilot-change-warning"),
      () => warnings.length
        ? dependencies.translate(
          "app.showCopilotChangePreview.warning.a.new.candidate.is.created.only.after",
          { p1: warnings.join(", ") },
        )
        : dependencies.translate("app.showCopilotChangePreview.a.new.candidate.is.created.only.after.confirmation"),
    );
    const confirm = dependencies.element("copilot-change-confirm") as HTMLButtonElement | null;
    const reject = dependencies.element("copilot-change-reject") as HTMLButtonElement | null;
    const refresh = dependencies.element("copilot-change-refresh");
    const rebase = dependencies.element("copilot-change-rebase") as HTMLButtonElement | null;
    if (confirm) confirm.disabled = false;
    if (reject) reject.disabled = false;
    if (refresh) refresh.hidden = true;
    if (rebase) {
      rebase.hidden = true;
      rebase.disabled = true;
    }

    dependencies.setPending({
      projectId,
      proposalId: preview.proposal_id,
      proposalSha256: preview.proposal_sha256,
      proposalRevision: preview.proposal_revision,
      candidateId: preview.candidate_id,
      intent,
    });
    review.hidden = false;
  };
}
