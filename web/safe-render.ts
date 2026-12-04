export function appendPlainTextWithBreaks(container: Element, value: unknown): void {
  const lines = String(value ?? "").split(/\r\n|\r|\n/);
  lines.forEach((line, index) => {
    if (index > 0) container.appendChild(document.createElement("br"));
    container.appendChild(document.createTextNode(line));
  });
}

export function appendCopilotMessage(container: Element, label: string, message: string): void {
  const strong = document.createElement("strong");
  strong.textContent = label;
  container.append(strong, document.createTextNode(" "));
  appendPlainTextWithBreaks(container, message);
}
