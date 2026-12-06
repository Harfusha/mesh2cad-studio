export type LocalizedCopilotText = string | (() => string);

export interface LocalizedCopilotMessageDependencies {
  appendMessage(container: Element, label: string, message: string): void;
  bindText(target: Element | null, render: LocalizedCopilotText): Element | null;
  document: Pick<Document, "createElement">;
}

export function createLocalizedCopilotMessageAppender(
  dependencies: LocalizedCopilotMessageDependencies,
): (container: Element, label: LocalizedCopilotText, message: LocalizedCopilotText) => void {
  return (container, label, message) => {
    dependencies.appendMessage(container, "", typeof message === "function" ? "" : message);
    dependencies.bindText(container.querySelector("strong"), label);
    if (typeof message === "function") {
      const body = dependencies.document.createElement("span");
      dependencies.bindText(body, message);
      container.append(body);
    }
  };
}
