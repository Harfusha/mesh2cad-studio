import assert from 'node:assert/strict';
import test from 'node:test';
import { renderDesignProposal } from '../web/app/design-proposal.mts';

interface FakeControl { value: string; checked: boolean }

function fixture() {
  const values = new Map<string, FakeControl>();
  const labels = new Map<string, string>();
  let updated = 0;
  const get = (id: string) => {
    const control = values.get(id) ?? { value: '', checked: true };
    values.set(id, control);
    return control;
  };
  return {
    values,
    labels,
    render(proposal: Parameters<typeof renderDesignProposal>[1]) {
      renderDesignProposal({
        valueControl: id => get(id) as unknown as HTMLInputElement,
        checkbox: id => get(id) as unknown as HTMLInputElement,
        element: id => ({ id } as unknown as HTMLElement),
        bindText: (target, renderText) => { if (target) labels.set((target as unknown as { id: string }).id, renderText()); },
        translate: (key, params) => key + ':' + (params?.['p1'] ?? ''),
        controls: () => { updated += 1; },
      }, proposal);
    },
    get updated() { return updated; },
  };
}

test('renders finite dimensions and mounting points while clearing explicit acknowledgements', () => {
  const state = fixture();
  state.render({
    collision_result: 'CLEAR',
    constraints: { clearance_mm: 0.3, forbidden_volumes: [{ center: [1, 2, 3], radius: 4 }] },
    geometry: {
      wall_mm: 4, guard_height_mm: 8, hole_diameter_mm: 2, assembly_travel_mm: 25,
      outer_length_mm: 100.126, outer_width_mm: 70,
    },
    assembly_sweep: { path_start_offset_z_mm: 12.345 },
    suggested_mounting_points: [{ x_mm: -12, y_mm: 6 }, { x_mm: 12, y_mm: -6 }],
  });

  assert.equal(state.values.get('da-clearance')?.value, '0.3');
  assert.equal(state.values.get('da-height')?.value, '8');
  assert.equal(state.values.get('da-forbidden')?.value, '[{\"center\":[1,2,3],\"radius\":4}]');
  assert.equal(state.values.get('da-mounts')?.value, '-12,6\n12,-6');
  assert.equal(state.values.get('da-unknown-ack')?.checked, false);
  assert.equal(state.values.get('da-build-confirm')?.checked, false);
  assert.equal(state.labels.get('da-report')?.includes('100.13 × 70 × 8'), true);
  assert.equal(state.labels.get('da-report')?.includes('12.35'), true);
  assert.equal(state.updated, 1);
});

test('preserves empty dimension text when geometry is incomplete and reports collisions', () => {
  const state = fixture();
  state.render({
    collision_result: 'POSSIBLE_COLLISION',
    geometry: { outer_length_mm: 12 },
    suggested_mounting_points: [],
  });

  assert.equal(state.labels.get('da-report')?.startsWith('app.renderDesignProposal.the.proposed.assembly.path.may.collide.with.the:'), true);
  assert.equal(state.labels.get('da-report')?.includes('dimension.mm'), false);
  assert.equal(state.labels.get('da-report')?.includes('assembly.path.length'), false);
  assert.equal(state.values.get('da-mounts')?.value, '');
});
