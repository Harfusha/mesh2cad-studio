export interface DesignProposal {
  collision_result?: string;
  constraints?: {
    clearance_mm?: number;
    forbidden_volumes?: unknown;
  };
  geometry?: {
    wall_mm?: number;
    guard_height_mm?: number;
    hole_diameter_mm?: number;
    assembly_travel_mm?: number;
    outer_length_mm?: number;
    outer_width_mm?: number;
  };
  assembly_sweep?: { path_start_offset_z_mm?: number };
  suggested_mounting_points: readonly { x_mm: number; y_mm: number }[];
}

interface Dependencies {
  valueControl(id: string): HTMLInputElement | HTMLTextAreaElement;
  checkbox(id: string): HTMLInputElement;
  element(id: string): HTMLElement | null;
  bindText(element: Element | null, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  controls(): void;
}

export function renderDesignProposal(dependencies: Dependencies, proposal: DesignProposal): void {
  const { valueControl, checkbox, element, bindText, translate, controls } = dependencies;
  const collision = proposal.collision_result === 'POSSIBLE_COLLISION';
  const geometry = proposal.geometry ?? {};
  const values: Record<string, number | undefined> = {
    'da-clearance': proposal.constraints?.clearance_mm,
    'da-wall': geometry.wall_mm,
    'da-height': geometry.guard_height_mm,
    'da-hole': geometry.hole_diameter_mm,
    'da-travel': geometry.assembly_travel_mm,
  };
  for (const [id, value] of Object.entries(values)) {
    if (Number.isFinite(value)) valueControl(id).value = String(value);
  }
  if (Array.isArray(proposal.constraints?.forbidden_volumes)) {
    valueControl('da-forbidden').value = JSON.stringify(proposal.constraints.forbidden_volumes);
  }

  const size = [geometry.outer_length_mm, geometry.outer_width_mm, geometry.guard_height_mm];
  const dimensions = () => size.every(Number.isFinite)
    ? translate('app.renderDesignProposal.proposed.outer.dimension.mm', {
      p1: size.map(value => Number(value!.toFixed(2))).join(' × '),
    })
    : '';
  const path = proposal.assembly_sweep?.path_start_offset_z_mm;
  const travel = () => Number.isFinite(path)
    ? translate('app.renderDesignProposal.checked.assembly.path.length.mm', { p1: Number(path!.toFixed(2)) })
    : '';
  bindText(element('da-report'), () => (
    (collision
      ? translate('app.renderDesignProposal.the.proposed.assembly.path.may.collide.with.the')
      : translate('app.renderDesignProposal.the.proposal.is.ready.for.review'))
    + translate('app.renderDesignProposal.incomplete.scan.coverage.prevents.checking.the.entire.clearance')
    + dimensions() + travel()
    + translate('app.renderDesignProposal.this.check.assumes.straight.insertion.from.above.and')
  ));
  valueControl('da-mounts').value = proposal.suggested_mounting_points
    .map(point => point.x_mm + ',' + point.y_mm)
    .join('\n');
  checkbox('da-unknown-ack').checked = false;
  checkbox('da-build-confirm').checked = false;
  controls();
}
