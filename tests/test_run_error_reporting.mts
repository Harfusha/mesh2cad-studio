import assert from "node:assert/strict";
import { test } from "node:test";

const moduleUrl = new URL("../web/app/run-error-reporting.mts", import.meta.url).href;

interface RunDependencies {
  report(message: () => string, kind: "error"): void;
  friendlyErrorMessage(error: unknown): string | undefined;
  fallbackMessage(): string;
}

type RunAction = () => unknown | Promise<unknown>;
type Run = (action: RunAction, shouldReport?: () => boolean) => Promise<void>;
type CreateRun = (dependencies: RunDependencies) => Run;

async function loadRunFactory(): Promise<CreateRun> {
  let loaded: unknown;
  try {
    loaded = await import(moduleUrl);
  } catch {
    assert.fail("Run error-reporting module is not available.");
  }
  assert.ok(typeof (loaded as { createRunErrorReporting?: unknown }).createRunErrorReporting === "function");
  return (loaded as { createRunErrorReporting: CreateRun }).createRunErrorReporting;
}

test("reports the friendly error by default", async () => {
  const createRunErrorReporting = await loadRunFactory();
  let reported: { message: () => string; kind: string } | undefined;
  const run = createRunErrorReporting({
    report: (message, kind) => { reported = { message, kind }; },
    friendlyErrorMessage: () => "Friendly failure",
    fallbackMessage: () => "Generic failure",
  });

  await run(async () => { throw new Error("internal failure"); });

  assert.equal(reported?.kind, "error");
  assert.equal(reported?.message(), "Friendly failure");
});

test("does not report when caller suppresses an action failure", async () => {
  const createRunErrorReporting = await loadRunFactory();
  let reportCount = 0;
  const run = createRunErrorReporting({
    report: () => { reportCount += 1; },
    friendlyErrorMessage: () => undefined,
    fallbackMessage: () => "Generic failure",
  });

  await run(async () => { throw new Error("stale action"); }, () => false);

  assert.equal(reportCount, 0);
});

test("uses the fallback when no friendly error message exists", async () => {
  const createRunErrorReporting = await loadRunFactory();
  let message: (() => string) | undefined;
  const run = createRunErrorReporting({
    report: value => { message = value; },
    friendlyErrorMessage: () => undefined,
    fallbackMessage: () => "Generic failure",
  });

  await run(async () => { throw new Error("unknown failure"); });

  assert.equal(message?.(), "Generic failure");
});
