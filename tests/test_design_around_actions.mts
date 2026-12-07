import assert from 'node:assert/strict';
import test from 'node:test';
import { createDesignAroundActions } from '../web/dist/app/design-around-actions.mjs';

type Proposal = {
  design_proposal_id: string;
  revision?: number;
  collision_result?: string;
  suggested_mounting_points: readonly { x_mm: number; y_mm: number }[];
};

function fixture() {
  let project: { id: string } | null = { id: 'project-1' };
  let asset: { asset_id: string; calibrated: boolean } | null = { asset_id: 'scan-1', calibrated: true };
  let proposal: Proposal | null = null;
  let generation = 0;
  let currentRevision = 4;
  let response: unknown = {};
  const values = new Map<string, string>([
    ['da-clearance', '0.5'], ['da-wall', '2'], ['da-height', '8'],
    ['da-hole', '3'], ['da-travel', '12'], ['da-forbidden', '[]'], ['da-mounts', '1,2\n3,4\n5,6\n7,8'],
  ]);
  const checks = new Map<string, boolean>([
    ['da-frame-confirm', true], ['da-build-confirm', true], ['da-unknown-ack', true],
  ]);
  const calls: unknown[][] = [];
  const reports: string[] = [];
  const labels = new Map<string, string>();
  const downloads: unknown[] = [];
  const actions = createDesignAroundActions({
    project: () => project,
    asset: () => asset,
    proposal: () => proposal,
    revision: () => currentRevision,
    generation: () => generation,
    invalidate() { generation += 1; proposal = null; },
    value: id => values.get(id) ?? '',
    checked: id => checks.get(id) ?? false,
    setChecked: (id, value) => checks.set(id, value),
    setValidation: render => labels.set('da-validation', render()),
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    localizedError: render => new Error(render()),
    async api(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<unknown> {
      calls.push([path, method, body]);
      return response;
    },
    updateRevision: value => { currentRevision = value; },
    renderProposal: value => { proposal = value; },
    report: render => reports.push(render()),
    showDownloads: value => downloads.push(value),
  });
  return {
    actions, values, checks, calls, reports, labels, downloads,
    setResponse(value: unknown) { response = value; },
    setProject(value: typeof project) { project = value; },
    setAsset(value: typeof asset) { asset = value; },
    setProposal(value: Proposal | null) { proposal = value; },
    get proposal() { return proposal; },
    get revision() { return currentRevision; },
    get generation() { return generation; },
  };
}

test('propose validates input, sends current project revision, and renders only current result', async () => {
  const state = fixture();
  const response: Proposal = { design_proposal_id: 'proposal-1', revision: 5, suggested_mounting_points: [] };
  state.setResponse(response);
  await state.actions.propose();

  assert.deepEqual(state.calls[0], [
    '/projects/project-1/design-around/propose',
    'POST',
    {
      expected_revision: 4, asset_id: 'scan-1', reference_frame_confirmed: true,
      clearance_mm: 0.5, wall_mm: 2, guard_height_mm: 8, hole_diameter_mm: 3,
      assembly_travel_mm: 12, assembly_direction: 'APPROACH_NEG_Z', forbidden_volumes: [],
    },
  ]);
  assert.equal(state.proposal, response);
  assert.equal(state.revision, 5);
  assert.equal(state.generation, 1);
  assert.equal(state.checks.get('da-frame-confirm'), false);
  assert.match(state.reports[0] ?? '', /proposal.is.ready.for.review/);
});

test('saved design proposals load without a transient response revision', async () => {
  const state = fixture();
  const proposal = { design_proposal_id: 'saved-proposal', suggested_mounting_points: [] };
  state.setResponse([proposal]);
  await state.actions.loadProposal();

  assert.deepEqual(state.calls[0], ['/projects/project-1/design-around/proposals?asset_id=scan-1', undefined, undefined]);
  assert.equal(state.proposal, proposal);
  assert.match(state.reports[0] ?? '', /saved.protective.frame.proposal.loaded/);
});

test('propose rejects invalid forbidden JSON, non-positive dimensions, and unconfirmed frame', async () => {
  const state = fixture();
  state.values.set('da-forbidden', '{');
  await assert.rejects(state.actions.propose(), /excluded.regions.are.not.valid.json/);
  state.values.set('da-forbidden', '[]');
  state.values.set('da-wall', '0');
  await assert.rejects(state.actions.propose(), /dimensions.must.be.valid.positive.numbers/);
  state.values.set('da-wall', '2');
  state.checks.set('da-frame-confirm', false);
  await assert.rejects(state.actions.propose(), /confirm.the.part.local.orientation.first/);
  assert.equal(state.calls.length, 0);
  assert.equal(state.generation, 0);
});

test('build requires confirmations, no collision, and exactly four finite mounting points', async () => {
  const state = fixture();
  await assert.rejects(state.actions.build(), /confirm.both.the.mounting.points/);
  state.checks.set('da-build-confirm', true);
  state.checks.set('da-unknown-ack', true);
  state.setProposal({ design_proposal_id: 'collision', revision: 4, collision_result: 'POSSIBLE_COLLISION', suggested_mounting_points: [] });
  await assert.rejects(state.actions.build(), /assembly.path.collision.prevents.cad.creation/);
  state.setProposal({ design_proposal_id: 'proposal-1', revision: 4, suggested_mounting_points: [] });
  state.values.set('da-mounts', '1,2\n3,4');
  await assert.rejects(state.actions.build(), /four.explicitly.confirmed.mounting.points/);
  state.values.set('da-mounts', '1,2\n3,4\n5,6\n7,Infinity');
  await assert.rejects(state.actions.build(), /invalid.mounting.point.on.row/);
  assert.equal(state.calls.length, 0);
});

test('build sends explicitly confirmed points and reports verification without overstating it', async () => {
  const state = fixture();
  state.setProposal({ design_proposal_id: 'proposal-1', revision: 4, suggested_mounting_points: [] });
  const result = { revision: 5, validation: { step_reimport: true, solid_count: 1 }, artifacts: { step: 'asset' } };
  state.setResponse(result);
  await state.actions.build();

  assert.deepEqual(state.calls[0], [
    '/projects/project-1/design-around/build', 'POST',
    {
      expected_revision: 4, asset_id: 'scan-1', design_proposal_id: 'proposal-1',
      mounting_points: [{ x_mm: 1, y_mm: 2 }, { x_mm: 3, y_mm: 4 }, { x_mm: 5, y_mm: 6 }, { x_mm: 7, y_mm: 8 }],
      user_confirmed: true, acknowledge_incomplete_scan: true,
    },
  ]);
  assert.equal(state.revision, 5);
  assert.equal(state.checks.get('da-build-confirm'), false);
  assert.equal(state.checks.get('da-unknown-ack'), false);
  assert.match(state.labels.get('da-validation') ?? '', /step.file.was.reimported/);
  assert.deepEqual(state.downloads, [result.artifacts]);
});

test('design-around rejects malformed API results before updating project state', async () => {
  const state = fixture();
  state.setResponse({ design_proposal_id: 'proposal-1', revision: -1, suggested_mounting_points: [] });
  await assert.rejects(state.actions.propose(), /missing its revision/);
  assert.equal(state.revision, 4);
  assert.equal(state.proposal, null);

  state.setResponse([{ design_proposal_id: 'proposal-1', revision: 5, suggested_mounting_points: [{}] }]);
  await assert.rejects(state.actions.loadProposal(), /missing required fields/);
  assert.equal(state.proposal, null);

  state.setProposal({ design_proposal_id: 'proposal-1', revision: 4, suggested_mounting_points: [] });
  state.setResponse({ revision: 5 });
  await assert.rejects(state.actions.build(), /missing required fields/);
  assert.equal(state.revision, 4);

  state.setResponse([{}]);
  await assert.rejects(state.actions.loadExports(), /Saved design exports response is invalid/);
  assert.deepEqual(state.downloads, []);
});
