import assert from "node:assert/strict";
import test from "node:test";
import type {
  candidateHasEditableParameters as CandidateHasEditableParameters,
  createParameterLabels as CreateParameterLabels,
  createCandidateEditableParameterCheck as CreateCandidateEditableParameterCheck,
  parameterKeys as ParameterKeys,
  usesStoredProposalIr as UsesStoredProposalIr,
} from "../web/app/cad-parameter-policy.mts";

const policy = await import(new URL("../web/dist/app/cad-parameter-policy.mjs", import.meta.url).href) as {
  candidateHasEditableParameters: typeof CandidateHasEditableParameters;
  createCandidateEditableParameterCheck: typeof CreateCandidateEditableParameterCheck;
  createParameterLabels: typeof CreateParameterLabels;
  parameterKeys: typeof ParameterKeys;
  usesStoredProposalIr: typeof UsesStoredProposalIr;
};

test("CAD parameter policy keeps family keys and stored-IR routing", () => {
  assert.deepEqual(policy.parameterKeys("COAXIAL_THROUGH_BORE_SLEEVE"), ["outer_radius", "bore_radius", "height"]);
  assert.deepEqual(policy.parameterKeys("ANGLE_BRACKET_L"), ["arm_length_x", "arm_length_z", "width", "thickness", "hole_diameter"]);
  assert.deepEqual(policy.parameterKeys("GENERAL_ARBITRARY"), ["bbox_x", "bbox_y", "bbox_z", "point_count"]);
  assert.deepEqual(policy.parameterKeys("ORGANIC_SPLINE_PROFILE"), ["overall_length_mm", "profile_height_mm", "extrusion_depth_mm", "control_points_count"]);
  assert.deepEqual(policy.parameterKeys("STEPPED_ROTARY_SHAFT"), ["total_length_mm", "stage_count", "max_diameter_mm", "min_diameter_mm"]);
  assert.deepEqual(policy.parameterKeys("PLATE_FOUR_HOLES"), ["length", "width", "thickness", "hole_diameter", "pitch_x", "pitch_y"]);
  assert.deepEqual(policy.parameterKeys("unknown"), policy.parameterKeys("PLATE_FOUR_HOLES"));
  assert.equal(policy.usesStoredProposalIr("STEPPED_ROTARY_SHAFT"), true);
  assert.equal(policy.usesStoredProposalIr("CIRCULAR_FLANGE_BOLT_CIRCLE"), true);
  assert.equal(policy.usesStoredProposalIr("SWEPT_PIPE_ELBOW"), true);
  assert.equal(policy.usesStoredProposalIr("PLATE_FOUR_HOLES"), false);
});

test("parameter labels resolve translations when read", () => {
  let locale = "en";
  const labels = policy.createParameterLabels((key) => `${locale}:${key}`);

  assert.equal(labels.length, "en:app.module.length.mm");
  locale = "cs";
  assert.equal(labels.length, "cs:app.module.length.mm");
  assert.equal(Object.keys(labels).length, 23);
});

test("editable candidate policy rejects malformed, unsupported and compiler candidates", () => {
  const valid = { cad_ir: { family: "PLATE_FOUR_HOLES", parameters: Object.fromEntries(
    policy.parameterKeys("PLATE_FOUR_HOLES").map((key) => [key, { value: 1 }]),
  ) } };

  assert.equal(policy.candidateHasEditableParameters(valid), true);
  assert.equal(policy.candidateHasEditableParameters(valid, () => true), false);
  assert.equal(policy.candidateHasEditableParameters(null), false);
  assert.equal(policy.candidateHasEditableParameters({ cad_ir: { family: "unsupported", parameters: {} } }), false);
  assert.equal(policy.candidateHasEditableParameters({ cad_ir: { family: "PLATE_FOUR_HOLES", parameters: {} } }), false);
});

test("editable parameter check binds compiler-candidate policy", () => {
  const candidate = { cad_ir: { family: "PLATE_FOUR_HOLES", parameters: Object.fromEntries(
    policy.parameterKeys("PLATE_FOUR_HOLES").map((key) => [key, { value: 1 }]),
  ) } };
  const isCompilerCandidate = (value: unknown) => value === candidate;

  assert.equal(policy.createCandidateEditableParameterCheck(isCompilerCandidate)(candidate), false);
  assert.equal(policy.createCandidateEditableParameterCheck(() => false)(candidate), true);
});
