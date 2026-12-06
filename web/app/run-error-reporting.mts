export interface RunErrorReportingDependencies {
  report(message: () => string, kind: "error"): void;
  friendlyErrorMessage(error: unknown): string | undefined;
  fallbackMessage(): string;
}

export type RunAction = () => unknown | Promise<unknown>;

export interface FriendlyErrorMessageDependencies {
  friendlyErrorMessage(error: unknown): string | undefined;
  fallbackMessage(): string;
}

export function createFriendlyErrorMessage(dependencies: FriendlyErrorMessageDependencies) {
  return (error: unknown): string =>
    dependencies.friendlyErrorMessage(error) || dependencies.fallbackMessage();
}

export function createRunErrorReporting(dependencies: RunErrorReportingDependencies) {
  return async function run(action: RunAction, shouldReport: () => boolean = () => true): Promise<void> {
    try {
      await action();
    } catch (error: unknown) {
      if (!shouldReport()) return;
      dependencies.report(
        () => dependencies.friendlyErrorMessage(error) || dependencies.fallbackMessage(),
        "error",
      );
    }
  };
}
