import { parseCopilotResponse, type CopilotResponse } from "./copilot-message-actions.mjs";
import type { LocalizedCopilotText } from "./localized-copilot-message.mjs";

export interface CopilotMessageProject {
  id: string;
}

export type AppendCopilotMessage = (
  container: Element,
  label: LocalizedCopilotText,
  message: LocalizedCopilotText,
) => void;

export interface CopilotMessageDependencies {
  document: Pick<Document, "createElement">;
  input(): HTMLInputElement | null;
  history(): HTMLElement | null;
  element(id: string): HTMLElement | null;
  currentProject(): CopilotMessageProject | null;
  currentCandidateId(): string | null;
  projectSelectionGeneration(): number;
  candidateSelectionGeneration(): number;
  revision(): number;
  api(path: string, method: string, body: unknown): Promise<unknown>;
  run(action: () => Promise<void>): Promise<void>;
  appendMessage: AppendCopilotMessage;
  bindText(target: Element | null, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  report(message: () => string): void;
  applyResponse(
    response: CopilotResponse,
    message: string,
    projectId: string,
    isCurrent: () => boolean,
  ): Promise<void>;
}

export function extractCopilotCadQuery(reply: string): string | null {
  const match = reply.match(/```(?:python)?\s*([\s\S]*?)```/)
    || reply.includes("cadquery") || reply.includes("import cq");
  if (!match) return null;
  const code = typeof match === "object" && match !== null && match[1]
    ? match[1].trim()
    : reply.trim();
  return code.includes("cq") || code.includes("cadquery") ? code : null;
}

function renderAssistantMessage(
  dependencies: CopilotMessageDependencies,
  history: HTMLElement,
  response: CopilotResponse,
  isCurrent: () => boolean,
): void {
  const message = dependencies.document.createElement("div");
  message.className = "copilot-message copilot-message-assistant";
  dependencies.appendMessage(
    message,
    () => dependencies.translate("app.sendCopilotMessage.ai.assistant"),
    response.reply ?? "",
  );

  const code = extractCopilotCadQuery(response.reply ?? "");
  if (code) {
    const toolbar = dependencies.document.createElement("div");
    toolbar.className = "copilot-code-actions";
    const button = dependencies.document.createElement("button");
    button.type = "button";
    button.className = "btn-apply-to-editor";
    dependencies.bindText(button, () => dependencies.translate("app.sendCopilotMessage.copy.to.code.editor"));
    button.onclick = () => {
      if (!isCurrent()) return;
      const editor = dependencies.element("hub-code-editor");
      const details = dependencies.element("hub-code-details");
      if (editor instanceof HTMLTextAreaElement) {
        editor.value = code;
        if (details instanceof HTMLDetailsElement) details.open = true;
        editor.scrollIntoView({ behavior: "smooth", block: "center" });
        const status = dependencies.element("hub-code-status");
        if (status) dependencies.bindText(status, () => dependencies.translate("app.sendCopilotMessage.code.inserted.from.the.ai.assistant.click.build"));
        dependencies.report(() => dependencies.translate("app.sendCopilotMessage.ai.generated.cadquery.code.copied.to.the.editor"));
      }
    };
    toolbar.append(button);
    message.append(toolbar);
  }

  history.append(message);
  history.scrollTop = history.scrollHeight;
}

export function createCopilotMessageHandler(dependencies: CopilotMessageDependencies) {
  return (): Promise<void> => {
    const input = dependencies.input();
    if (!input) return Promise.resolve();
    const message = input.value.trim();
    if (!message) return Promise.resolve();

    const project = dependencies.currentProject();
    if (!project) {
      dependencies.report(() => dependencies.translate("app.sendCopilotMessage.select.or.create.a.project.first"));
      return Promise.resolve();
    }

    const projectGeneration = dependencies.projectSelectionGeneration();
    const candidateGeneration = dependencies.candidateSelectionGeneration();
    const candidateId = dependencies.currentCandidateId();
    const expectedRevision = dependencies.revision();
    const isCurrent = (): boolean => dependencies.currentProject()?.id === project.id
      && dependencies.projectSelectionGeneration() === projectGeneration
      && dependencies.candidateSelectionGeneration() === candidateGeneration;

    const history = dependencies.history();
    let thinking: HTMLElement | null = null;
    if (history) {
      const user = dependencies.document.createElement("div");
      user.className = "copilot-message copilot-message-user";
      dependencies.appendMessage(user, () => dependencies.translate("copy.you"), message);
      history.append(user);

      thinking = dependencies.document.createElement("div");
      thinking.id = "copilot-thinking";
      thinking.className = "copilot-message copilot-message-thinking";
      dependencies.appendMessage(
        thinking,
        () => dependencies.translate("app.sendCopilotMessage.ai.assistant"),
        () => dependencies.translate("app.sendCopilotMessage.analyzing.cad.geometry.with.the.configured.local.model"),
      );
      history.append(thinking);
      history.scrollTop = history.scrollHeight;
    }
    input.value = "";

    return dependencies.run(async () => {
        try {
          const response = parseCopilotResponse(await dependencies.api(
            `/projects/${project.id}/ai/copilot-tune`,
            "POST",
            { message, candidate_id: candidateId, expected_revision: expectedRevision },
          ));
          thinking?.remove();
          if (!isCurrent()) return;
          if (history) renderAssistantMessage(dependencies, history, response, isCurrent);
          await dependencies.applyResponse(response, message, project.id, isCurrent);
        } catch (error: unknown) {
          thinking?.remove();
          if (!isCurrent()) return;
          const detail = error instanceof Error ? error.message : String(error);
          dependencies.report(() => dependencies.translate("copy.ai.assistant.error", { p1: detail }));
        }
      });
  };
}
