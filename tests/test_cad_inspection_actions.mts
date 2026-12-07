import assert from 'node:assert/strict';
import test from 'node:test';
import { createCadInspectionActions } from '../web/dist/app/cad-inspection-actions.mjs';

function fixture() {
  let projectId: string | undefined = 'project-1';
  const calls: unknown[][] = [];
  const responses: unknown[] = [];
  const messages: string[] = [];
  const status: string[] = [];
  const editor = { value: '' } as HTMLTextAreaElement;
  const details = { open: false } as HTMLDetailsElement;
  const sectionDetails = { hidden: true, open: false, scrollIntoView() {} } as HTMLDetailsElement;
  const perimeter: string[] = [];
  const entities: string[] = [];
  const code = { value: '' } as HTMLTextAreaElement;
  const perimeterElement = {} as HTMLElement;
  const entitiesElement = {} as HTMLElement;
  const svgs: string[] = [];
  const action = createCadInspectionActions({
    projectId: () => projectId,
    api: async (path, method, body) => {
      calls.push([path, method, body]);
      const response = responses.shift();
      if (response instanceof Error) throw response;
      return response;
    },
    editor: () => editor,
    codeDetails: () => details,
    status: () => null,
    sectionDetails: () => sectionDetails,
    sectionPerimeter: () => perimeterElement,
    sectionEntities: () => entitiesElement,
    sectionCode: () => code,
    showSvg: svg => svgs.push(svg),
    bindText: (element, render) => {
      const text = render();
      if (element === null) status.push(text);
      else if (element === perimeterElement) perimeter.push(text);
      else if (element === entitiesElement) entities.push(text);
    },
    translate: (key, values) => `${key}${values ? `:${JSON.stringify(values)}` : ''}`,
    report: render => messages.push(render()),
    errorMessage: error => error instanceof Error ? error.message : String(error),
  });
  return {
    action, calls, responses, messages, status, editor, details, sectionDetails, perimeter, entities, code, svgs,
    setProjectId(value: string | undefined) { projectId = value; },
    perimeterElement, entitiesElement,
  };
}

test('CAD symmetry action validates response and updates code and status', async () => {
  const state = fixture();
  state.responses.push({
    cadquery_script: 'result = Workplane("XY")',
    pattern: { is_pattern: true, count: 4, pitch_circle_diameter_mm: 24, missing_instances_count: 0 },
  });
  await state.action.detectSymmetry();
  assert.deepEqual(state.calls, [['/projects/project-1/cad/symmetry-detect', 'POST', { tolerance_mm: 0.5 }]]);
  assert.equal(state.editor.value, 'result = Workplane("XY")');
  assert.equal(state.details.open, true);
  assert.match(state.messages[0] ?? '', /circular.pattern/);
});

test('CAD section action validates response before updating the view', async () => {
  const state = fixture();
  state.responses.push({ total_perimeter_mm: 48, line_count: 4, arc_count: 0, svg_data: '<svg/>', cadquery_sketch: 'section' });
  await state.action.extractSection();
  assert.deepEqual(state.calls, [['/projects/project-1/cad/section-slice', 'POST', { normal: [0, 0, 1], offset_d: 0 }]]);
  assert.equal(state.sectionDetails.hidden, false);
  assert.equal(state.sectionDetails.open, true);
  assert.deepEqual(state.svgs, ['<svg/>']);
  assert.deepEqual(state.perimeter, ['48 mm']);
  assert.match(state.entities[0] ?? '', /app.module.lines.arcs/);
  assert.equal(state.code.value, 'section');
  assert.match(state.messages[0] ?? '', /section.extracted/);
});

test('CAD inspection actions report absent project and malformed server responses', async () => {
  const state = fixture();
  state.setProjectId(undefined);
  await state.action.detectSymmetry();
  assert.match(state.messages[0] ?? '', /select.or.create.a.project.first/);
  assert.equal(state.calls.length, 0);

  state.setProjectId('project-1');
  state.responses.push({ total_perimeter_mm: Number.NaN, line_count: 2, arc_count: 0 });
  await state.action.extractSection();
  assert.match(state.messages[1] ?? '', /Section response is invalid/);
  assert.equal(state.sectionDetails.hidden, true);
});
