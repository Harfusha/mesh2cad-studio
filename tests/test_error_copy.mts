// These regression cases explicitly exercise Czech copy; first-run English is tested in test_i18n.mts.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import test from "node:test";
import { loadClassicScript } from "./helpers/load_classic_script.mts";

const require = createRequire(import.meta.url);
const i18n = require("../web/dist/app/i18n-core.js") as { setLocale(locale: "en" | "cs"): string };
interface ErrorCopyApi {
  friendlyErrorMessage(error: unknown): string;
  cleaningConfirmationOutcome(result: unknown): { valid: boolean; message: string };
  cleaningScoreLabel(score: unknown): string;
  fixtureMeshReviewLabel(review: unknown): string;
  metrologyStatusLabel(metrology: unknown): string;
  candidateResultCopy(candidate: unknown): { state: "candidate" | "open_surface"; title: string; description: string };
  candidateSourceAssetId(candidate: unknown, projectAssets?: unknown): string;
  isCompilerCandidate(candidate: unknown): boolean;
  candidateCannotConfirmReason(candidate: unknown): string;
  savedCandidateValidation(candidate: unknown): Record<string, unknown> | null;
  mergeCandidateValidation(storedValidation: unknown, verifiedValidation: unknown): Record<string, unknown>;
}
const api = loadClassicScript<ErrorCopyApi>("error-copy.js", "Scan2CADErrorCopy");
const {
  friendlyErrorMessage, cleaningConfirmationOutcome, cleaningScoreLabel, fixtureMeshReviewLabel,
  metrologyStatusLabel, candidateResultCopy, candidateSourceAssetId, isCompilerCandidate,
  candidateCannotConfirmReason, savedCandidateValidation, mergeCandidateValidation,
} = api;
i18n.setLocale("cs");

test('keeps an estimated deviation separate from the confirmed scan scale', () => {
  const label = metrologyStatusLabel({calibrated:true, certified:false, rms_deviation_mm:0.037});
  assert.equal(label, 'Orientační odhad · bez ověřeného měřicího protokolu');
  assert.doesNotMatch(label, /bez kalibrace/i);
});

test('shows only a verified grade as metrology status', () => {
  assert.equal(metrologyStatusLabel({calibrated:true, certified:true, metrological_grade:'Grade A'}), 'Velmi vysoká shoda · A');
  assert.equal(metrologyStatusLabel({calibrated:true, certified:false, rms_deviation_mm:null}), 'Neověřeno');
});

test('explains why a point cloud needs a surface mesh', () => {
  const text = friendlyErrorMessage({data:{detail:{code:'SURFACE_TOPOLOGY_REQUIRED'}}});
  assert.match(text, /pouze body/);
  assert.match(text, /STL, OBJ nebo PLY/);
  assert.doesNotMatch(text, /SURFACE_TOPOLOGY_REQUIRED/);
});

test('a custom CAD model explains its supported edit path in both languages', () => {
  const error = {status:422,data:{detail:'COPILOT_FAMILY_UNSUPPORTED'}};
  assert.match(friendlyErrorMessage(error), /změnou CAD definice nebo skriptu/);
  i18n.setLocale('en');
  try {
    assert.match(friendlyErrorMessage(error), /Edit the CAD definition or script/);
    assert.doesNotMatch(friendlyErrorMessage(error), /COPILOT_FAMILY_UNSUPPORTED|file could not be read/);
  } finally { i18n.setLocale('cs'); }
});

test('explains an unsafe simplification and offers a source change', () => {
  const text = friendlyErrorMessage({data:{detail:'SIMPLIFICATION_DEVIATION_TOO_HIGH'}});
  assert.match(text, /bezpečný limit zjednodušení/);
  assert.match(text, /jednodušší síť se zachovanými důležitými detaily/);
  assert.doesNotMatch(text, /SIMPLIFICATION_DEVIATION_TOO_HIGH/);
});

test('describes the actual mesh guard that prevented reconstruction', () => {
  const cases: readonly (readonly [string, RegExp])[] = [
    ['BOUNDARY_GEOMETRY_CHANGED', /změnilo hranici sítě/],
    ['MESH_TOPOLOGY_CHANGED', /změnilo strukturu sítě/],
    ['COMPONENT_GAP_CLOSED', /uzavřelo mezeru mezi částmi sítě/],
  ];
  for (const [validation_reason, expected] of cases) {
    const detail = {code:'SIMPLIFICATION_DEVIATION_TOO_HIGH',validation_reason};
    assert.match(friendlyErrorMessage({data:{detail}}), expected);
  }
});

test('maps key backend error codes to Czech user-facing copy', () => {
  for (const code of [
    'MISSING_SCALE', 'UNKNOWN_GEOMETRY', 'UNITS_NOT_DECLARED', 'PHOTO_REVIEW_REQUIRED',
    'POSE_CONFIRMATION_REQUIRED', 'MODEL_IDENTITY_MISMATCH', 'CALIBRATION_CONFIRMATION_REQUIRED',
    'OPEN_SURFACE', 'INVALID_GEOMETRY'
  ]) {
    const message = friendlyErrorMessage({status:422,data:{detail:{code}}});
    assert.notEqual(message, code);
    assert.doesNotMatch(message, new RegExp(code));
    assert.match(message, /[áčďéěíňóřšťúůýž]/i);
  }
});

test('face evidence is described as advisory rather than an applied removal mask', () => {
  const label = fixtureMeshReviewLabel({status:'REVIEW_ONLY', face_count:100, proposed_face_count:4, uncertain_face_count:2});
  assert.match(label, /4 možných shod/);
  assert.match(label, /jen po samostatném potvrzení/);
  assert.equal(fixtureMeshReviewLabel(null), '');
});

test('simplification deviation is identified as an uncalibrated sample estimate', () => {
  const label = fixtureMeshReviewLabel({status:'REVIEW_ONLY',face_count:100,proposed_face_count:4,uncertain_face_count:2,
    after_preview:{new_boundary_edge_count:3,deviation:{kind:'SAMPLED_ESTIMATE',max_mm:.125}}});
  assert.match(label, /0,125 mm/);
  assert.match(label, /nejde o kalibrované měření/);
});

test('cleaning scores are approximate match indicators, not probabilities of correctness', () => {
  assert.match(cleaningScoreLabel(1), /orientační/i);
  assert.match(cleaningScoreLabel(1), /100 %/);
  assert.doesNotMatch(cleaningScoreLabel(1), /jistota/i);
  assert.match(cleaningScoreLabel(null), /neurčen/i);
  assert.match(cleaningScoreLabel(NaN), /neurčen/i);
  assert.match(cleaningScoreLabel(2), /neurčen/i);
});

test('a blocked cleaning confirmation keeps the user focused on the missing surface', () => {
  const outcome = cleaningConfirmationOutcome({status:'NEEDS_CLARIFICATION',reason:'SURFACE_TOPOLOGY_REQUIRED',candidate_created:false});
  assert.equal(outcome.valid, false);
  assert.match(outcome.message, /chybějícího povrchu/i);
  assert.doesNotMatch(outcome.message, /SURFACE_TOPOLOGY_REQUIRED/);
});

test('a cleaning result needs a validated candidate and STEP before success', () => {
  assert.equal(cleaningConfirmationOutcome({status:'REVIEW_REQUIRED'}).valid, false);
  assert.equal(cleaningConfirmationOutcome({status:'REVIEW_REQUIRED',candidate_id:'cad-test',validation:{status:'VALID'},artifacts:{'model.step':{id:'artifact-test'}}}).valid, true);
});

test('a verified open surface is usable but clearly identified', () => {
  const result = {status:'REVIEW_REQUIRED',candidate_id:'cad-test',validation:{status:'OPEN_SURFACE',brep_valid:true},artifacts:{'model.step':{id:'artifact-test'}}};
  const outcome = cleaningConfirmationOutcome(result);
  assert.equal(outcome.valid, true);
  assert.match(outcome.message, /otevřený povrch/i);
  assert.match(outcome.message, /neznámá/i);
  result.validation.brep_valid = false;
  assert.equal(cleaningConfirmationOutcome(result).valid, false);
});

test('an open candidate is not presented as a finished solid and names unknown removed areas', () => {
  const copy = candidateResultCopy({
    validation: {status:'OPEN_SURFACE',solid_count:0},
    lineage:{unknown_regions:[{reason:'REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN'}]},
  });
  assert.equal(copy.state,'open_surface');
  assert.match(copy.title,/otevřený povrch/i);
  assert.match(copy.title,/0 uzavřených těles/i);
  assert.match(copy.description,/odstraněná nebo zakrytá oblast zůstává neznámá/i);
  assert.doesNotMatch(copy.description,/doplněn|zrekonstruován/i);
});

test('an open candidate warns when simplification exceeds its review limit', () => {
  const copy = candidateResultCopy({
    validation: {
      status:'OPEN_SURFACE',
      solid_count:0,
      simplification_quality_review:{status:'REVIEW_REQUIRED'},
    },
  });
  assert.match(copy.description,/odhad odchylky překročil limit/i);
  assert.match(copy.description,/zkontrolujte náhled před použitím/i);
});

test('saved-candidate validation keeps the stored simplification review warning', () => {
  const stored = {
    status:'OPEN_SURFACE',
    simplification_quality_review:{status:'REVIEW_REQUIRED',reason:'SIMPLIFICATION_DEVIATION_TOO_HIGH'},
    simplification_deviation:{kind:'SAMPLED_ESTIMATE',max_mm:0.24,within_limit:false},
  };
  const verified = {status:'OPEN_SURFACE',solid_count:0,step_roundtrip_valid:true};
  const merged = mergeCandidateValidation(stored,verified);

  const qualityReview = merged['simplification_quality_review'] as { status: string };
  const deviation = merged['simplification_deviation'] as { max_mm: number };
  assert.equal(qualityReview.status,'REVIEW_REQUIRED');
  assert.equal(deviation.max_mm,0.24);
  assert.match(candidateResultCopy({validation:merged}).description,/odhad odchylky překročil limit/i);
});

test('finds the source scan in the persisted lineage source list', () => {
  assert.equal(candidateSourceAssetId({lineage:{source_assets:[{asset_id:'asset-source'}]}}), 'asset-source');
});

test('uses the sole project scan only when saved lineage omits its source link', () => {
  const projectAssets = [{asset_id:'asset-only'}];
  assert.equal(candidateSourceAssetId({lineage:{}}, projectAssets), 'asset-only');
  assert.equal(candidateSourceAssetId({lineage:{}}, [...projectAssets, {asset_id:'asset-other'}]), '');
});

for (const engine of ['CAD_IR_COMPILER_V1', 'CAD_SCRIPT_COMPILER_V1']) {
  test(`${engine} never borrows a project scan and explains the missing scan assessment`, () => {
    const candidate = {
      lineage: { schema_version: 1, source_frame_id: 'PARAMETRIC_INPUT', engine },
      validation: { status: 'VALID', solid_count: 1, brep_valid: true, step_roundtrip_valid: true },
      result_assessment: null,
    };
    assert.equal(isCompilerCandidate(candidate), true);
    assert.equal(candidateSourceAssetId(candidate, [{ asset_id: 'unrelated-scan' }]), '');
    assert.match(candidateResultCopy(candidate).description, /CAD definice/);
    assert.match(candidateCannotConfirmReason(candidate), /nemá posouzení vůči skenu/);
    assert.doesNotMatch(candidateCannotConfirmReason(candidate), /nepodařilo|selhal/);
  });
}

test('opens a saved candidate only from its integrity-checked stored validation', () => {
  for (const [candidate, expected] of [
    [{ validation: { status: 'VALID', step_roundtrip_valid: true } }, 'VALID'],
    [{ validation: { status: 'OPEN_SURFACE', solid_count: 0, step_roundtrip_valid: true } }, 'OPEN_SURFACE'],
    [{ validation: { status: 'VALID', brep_valid: true } }, 'VALID'],
    [{ validation: { status: 'OPEN_SURFACE', solid_count: 0, brep_valid: true } }, 'OPEN_SURFACE'],
  ] as const) {
    const validation = savedCandidateValidation(candidate);
    assert.ok(validation);
    assert.equal(validation['status'], expected);
  }
  assert.equal(savedCandidateValidation({validation:{status:'OPEN_SURFACE',solid_count:0,brep_valid:false}}), null);
  assert.equal(savedCandidateValidation({validation:{status:'OPEN_SURFACE',solid_count:0,step_roundtrip_valid:false}}), null);
  assert.equal(savedCandidateValidation({validation:{status:'UNKNOWN'}}), null);
});

test('a validated solid remains a reviewable CAD candidate', () => {
  const copy = candidateResultCopy({validation:{status:'VALID',solid_count:1}});
  assert.equal(copy.state,'candidate');
  assert.equal(copy.title,'Model čeká na vaši kontrolu');
});

test('warns when an open-surface draft exceeds its sampled simplification limit', () => {
  const copy = candidateResultCopy({validation:{
    status:'OPEN_SURFACE', solid_count:0,
    simplification_quality_review:{status:'REVIEW_REQUIRED',reason:'SIMPLIFICATION_DEVIATION_TOO_HIGH'},
  }});
  assert.match(copy.description,/odhad odchylky překročil limit zjednodušení/i);
  assert.match(copy.description,/zkontrolujte náhled/i);
});

test('explains unsupported scan types in plain Czech', () => {
  const message = friendlyErrorMessage({
    status: 422,
    data: { detail: { code: 'UNSUPPORTED_SCAN_TYPE' } },
  });

  assert.match(message, /PLY, OBJ nebo STL/);
  assert.doesNotMatch(message, /UNSUPPORTED_SCAN_TYPE|JSON/);
});

test('explains stale project revisions with a recovery action', () => {
  const message = friendlyErrorMessage({
    status: 409,
    data: { error: { code: 'REVISION_CONFLICT' } },
  });

  assert.match(message, /Projekt se mezitím změnil/);
  assert.match(message, /obnovte/i);
});

test('explains that an approximate size cannot calibrate a scan', () => {
  const message = friendlyErrorMessage({
    status: 409,
    data: { error: { code: 'APPROXIMATE_REFERENCE_IS_NOT_CALIBRATION' } },
  });

  assert.match(message, /Přibližný rozměr není kalibrace/);
  assert.doesNotMatch(message, /APPROXIMATE_REFERENCE_IS_NOT_CALIBRATION/);
});

test('explains shared-scale confirmation and source failures without exposing internal codes', () => {
  const messages: readonly (readonly [string, RegExp])[] = [
    ['SHARED_SCALE_CONFIRMATION_REQUIRED', /Potvrďte sdílení měřítka/],
    ['SHARED_SCALE_SOURCE_NOT_CONFIRMED_SCAN', /již potvrzeného skenu/],
    ['SHARED_SCALE_SOURCE_MUST_BE_DIFFERENT_ASSET', /jiný sken/],
  ];
  for (const [code, expected] of messages) {
    const message = friendlyErrorMessage({status:409,data:{error:{code}}});
    assert.match(message, expected);
    assert.doesNotMatch(message, new RegExp(code));
  }
});

test('maps malformed scans to a useful supported-format hint', () => {
  const message = friendlyErrorMessage({
    status: 422,
    data: { error: { code: 'PLY_HEADER_INVALID' } },
  });

  assert.match(message, /platný PLY, OBJ nebo STL/);
  assert.doesNotMatch(message, /PLY_HEADER_INVALID/);
});

test('explains an open surface and how to continue', () => {
  const message = friendlyErrorMessage({status: 422, data: {detail: {code: 'OPEN_SURFACE'}}});
  assert.match(message, /otevřená místa/);
  assert.match(message, /doplňte sken/i);
  assert.doesNotMatch(message, /OPEN_SURFACE/);
});

test('does not expose unknown internal errors', () => {
  const message = friendlyErrorMessage({
    status: 500,
    data: { error: { code: 'INTERNAL_ENGINE_STATE_42' } },
  });

  assert.doesNotMatch(message, /INTERNAL_ENGINE_STATE_42|500/);
  assert.match(message, /Zkuste akci znovu/);
});

test('explains when the smart reconstruction engine is unavailable', () => {
  const message = friendlyErrorMessage({
    status: 503,
    data: { detail: 'Smart reconstruction requires PyTorch. Install the optional dependency with: python -m pip install "[smart-gpu]".' },
  });

  assert.match(message, /tvorba modelu.*není dostupná/i);
  assert.match(message, /sken.*uložen/i);
  assert.doesNotMatch(message, /PyTorch|pip install|smart-gpu/);
});

test('preserves clear local validation messages', () => {
  assert.equal(
    friendlyErrorMessage(new Error('Zvolte jednotky skenu nebo zadejte známý rozměr.')),
    'Zvolte jednotky skenu nebo zadejte známý rozměr.',
  );
});

test('explains checksum failures without exposing internal error codes', () => {
  const error = new Error('DOWNLOAD_CHECKSUM_MISMATCH');
  Object.assign(error, { code: 'DOWNLOAD_CHECKSUM_MISMATCH' });
  const message = friendlyErrorMessage(error);

  assert.match(message, /neodpovídá uloženému výstupu/);
  assert.match(message, /nebyl uložen/);
  assert.doesNotMatch(message, /DOWNLOAD_CHECKSUM_MISMATCH/);
});
