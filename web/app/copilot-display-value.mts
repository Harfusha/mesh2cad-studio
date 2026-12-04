export function copilotDisplayValue(value: unknown): string | undefined {
  return typeof value === 'string' ? value : JSON.stringify(value);
}
