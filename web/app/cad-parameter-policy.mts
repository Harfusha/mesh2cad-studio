type DataRecord = Record<string, unknown>;

const plateKeys = ["length", "width", "thickness", "hole_diameter", "pitch_x", "pitch_y"] as const;
const sleeveKeys = ["outer_radius", "bore_radius", "height"] as const;
const bracketKeys = ["arm_length_x", "arm_length_z", "width", "thickness", "hole_diameter"] as const;
const generalKeys = ["bbox_x", "bbox_y", "bbox_z", "point_count"] as const;
const organicKeys = ["overall_length_mm", "profile_height_mm", "extrusion_depth_mm", "control_points_count"] as const;
const rotaryKeys = ["total_length_mm", "stage_count", "max_diameter_mm", "min_diameter_mm"] as const;
type ParameterKey = typeof plateKeys[number] | typeof sleeveKeys[number] | typeof bracketKeys[number] |
  typeof generalKeys[number] | typeof organicKeys[number] | typeof rotaryKeys[number];
const storedProposalIrFamilies = new Set(["STEPPED_ROTARY_SHAFT", "CIRCULAR_FLANGE_BOLT_CIRCLE", "SWEPT_PIPE_ELBOW"]);
const editableFamilies = new Set([
  "PLATE_FOUR_HOLES",
  "COAXIAL_THROUGH_BORE_SLEEVE",
  "ANGLE_BRACKET_L",
  "GENERAL_ARBITRARY",
  "ORGANIC_SPLINE_PROFILE",
  "STEPPED_ROTARY_SHAFT",
]);

function asRecord(value: unknown): DataRecord | null {
  return typeof value === "object" && value !== null ? value as DataRecord : null;
}

export function usesStoredProposalIr(family: unknown): boolean {
  return typeof family === "string" && storedProposalIrFamilies.has(family);
}

export function parameterKeys(family: unknown): readonly ParameterKey[] {
  switch (family) {
    case "COAXIAL_THROUGH_BORE_SLEEVE": return sleeveKeys;
    case "ANGLE_BRACKET_L": return bracketKeys;
    case "GENERAL_ARBITRARY": return generalKeys;
    case "ORGANIC_SPLINE_PROFILE": return organicKeys;
    case "STEPPED_ROTARY_SHAFT": return rotaryKeys;
    default: return plateKeys;
  }
}

export function createParameterLabels(translate: (key: string) => string): Readonly<Record<ParameterKey, string>> {
  return {
    get length() { return translate("app.module.length.mm"); },
    get width() { return translate("app.module.width.mm"); },
    get thickness() { return translate("app.module.thickness.mm"); },
    get hole_diameter() { return translate("app.module.hole.diameter.mm"); },
    get pitch_x() { return translate("app.module.x.spacing.mm"); },
    get pitch_y() { return translate("app.module.y.spacing.mm"); },
    get outer_radius() { return translate("app.module.outer.radius.mm"); },
    get bore_radius() { return translate("app.module.through.hole.radius.mm"); },
    get height() { return translate("app.module.sleeve.height.mm"); },
    get arm_length_x() { return translate("app.module.x.arm.length.mm"); },
    get arm_length_z() { return translate("app.module.z.arm.length.mm"); },
    get bbox_x() { return translate("app.module.x.dimension.mm"); },
    get bbox_y() { return translate("app.module.y.dimension.mm"); },
    get bbox_z() { return translate("app.module.z.dimension.mm"); },
    get point_count() { return translate("app.module.scan.point.count"); },
    get overall_length_mm() { return translate("app.module.overall.length.mm"); },
    get profile_height_mm() { return translate("app.module.profile.height.mm"); },
    get extrusion_depth_mm() { return translate("app.module.extrusion.depth.mm"); },
    get control_points_count() { return translate("app.module.control.point.count"); },
    get total_length_mm() { return translate("app.module.total.shaft.length.mm"); },
    get stage_count() { return translate("app.module.number.of.steps"); },
    get max_diameter_mm() { return translate("app.module.max.diameter.mm"); },
    get min_diameter_mm() { return translate("app.module.min.diameter.mm"); },
  };
}

export function candidateHasEditableParameters(
  candidate: unknown,
  isCompilerCandidate: (candidate: unknown) => boolean = () => false,
): boolean {
  if (isCompilerCandidate(candidate)) return false;

  const cadIr = asRecord(asRecord(candidate)?.["cad_ir"]);
  if (!cadIr) return false;
  const family = cadIr["family"] || "PLATE_FOUR_HOLES";
  if (typeof family !== "string" || !editableFamilies.has(family)) return false;

  const parameters = asRecord(cadIr["parameters"]);
  return parameterKeys(family).every((key) => {
    const parameter = asRecord(parameters?.[key]);
    return Number.isFinite(Number(parameter?.["value"]));
  });
}

export function createCandidateEditableParameterCheck(
  isCompilerCandidate: (candidate: unknown) => boolean,
): (candidate: unknown) => boolean {
  return (candidate) => candidateHasEditableParameters(candidate, isCompilerCandidate);
}
