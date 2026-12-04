export function formatCleanVector(
  value: unknown,
  locale: () => string,
  unknownLabel: () => string,
): string {
  if (!Array.isArray(value)) return unknownLabel();
  return value.map(component => Number(component).toLocaleString(locale(), { maximumFractionDigits: 3 })).join(', ');
}
