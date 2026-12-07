import assert from "node:assert/strict";
import test from "node:test";
import { createFrameRegistrationController, type FrameDocument, type FrameRegistrationDependencies } from "../web/app/frame-registration.mts";

function fixture(overrides: Partial<FrameRegistrationDependencies> = {}) {
  const events: string[] = [];
  const state = { projectId: "project-a", assetId: "asset-a", calibrated: true, frame: null as FrameDocument | null };
  const values: Record<string, string> = { rx: "1", ry: "2", rz: "3", tx: "4", ty: "5", tz: "6", reference: "fixture-a" };
  const dependencies: FrameRegistrationDependencies = {
    projectId: () => state.projectId,
    asset: () => state.assetId ? { asset_id: state.assetId, calibrated: state.calibrated } : null,
    frame: () => state.frame,
    setFrame: frame => { state.frame = frame; },
    api: async (path, method, body) => {
      events.push(`${method}:${path}`);
      if (method === "POST") events.push(JSON.stringify(body));
      return { status: "USER_CONFIRMED", revision: 12 };
    },
    revision: () => 11,
    updateRevision: revision => events.push(`revision:${String(revision)}`),
    input: id => values[id] ?? "",
    confirmed: () => true,
    clearConfirmation: () => events.push("clear-confirmation"),
    bindReport: render => events.push(`report:${render()}`),
    controls: () => events.push("controls"),
    clearDraft: () => events.push("clear-draft"),
    clearViewer: () => events.push("clear-viewer"),
    run: async work => work(),
    localizedError: message => new Error(message()),
    translate: key => key,
    report: render => events.push(`status:${render()}`),
    ...overrides,
  };
  return { events, state, values, subject: createFrameRegistrationController(dependencies) };
}

test("registers only explicitly confirmed finite frame values and stores returned revision", async () => {
  const subject = fixture();
  await subject.subject.register();
  assert.ok(subject.events.includes('POST:/projects/project-a/frame/register'));
  const request = subject.events.find(event => event.startsWith('{'));
  assert.ok(request, subject.events.join('\n'));
  assert.deepEqual(JSON.parse(request), {
    expected_revision: 11, asset_id: 'asset-a', rotation_deg: [1, 2, 3], translation_mm: [4, 5, 6],
    reference_id: 'fixture-a', user_confirmed: true,
  });
  assert.equal(subject.state.frame?.["status"], "USER_CONFIRMED");
  assert.ok(subject.events.includes("revision:12"));
  assert.ok(subject.events.includes("clear-viewer"));
});

test("rejects registration without explicit confirmation before API call", async () => {
  const subject = fixture({ confirmed: () => false });
  await assert.rejects(subject.subject.register(), /orientation.requires.explicit.confirmation/);
  assert.ok(!subject.events.some(event => event.startsWith("POST:")));
});

test("loads saved frame and leaves an unconfirmed response unconfirmed", async () => {
  const subject = fixture({ api: async () => ({ status: "PROPOSED", revision: 9 }) });
  await subject.subject.load();
  assert.equal(subject.state.frame, null);
  assert.ok(subject.events.some(event => event.includes('PROPOSED')));
  assert.ok(subject.events.includes("status:app.selectAsset.model.alignment.is.not.confirmed"));
});

test("rejects malformed frame responses before changing session state", async () => {
  const subject = fixture({ api: async () => ({ revision: 12 }) });
  await assert.rejects(subject.subject.load(), /missing valid status or revision/);
  assert.equal(subject.state.frame, null);
  assert.ok(!subject.events.includes("controls"));
});

test("rejects a registration response without a revision before reporting success", async () => {
  const subject = fixture({ api: async () => ({ status: "USER_CONFIRMED" }) });
  await assert.rejects(subject.subject.register(), /missing a valid revision/);
  assert.ok(!subject.events.some(event => event.startsWith("revision:")));
  assert.ok(!subject.events.some(event => event.startsWith("status:")));
});
