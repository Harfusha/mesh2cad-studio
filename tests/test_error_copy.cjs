const assert = require('node:assert/strict');
const test = require('node:test');
const { friendlyErrorMessage, cleaningConfirmationOutcome, cleaningScoreLabel, fixtureMeshReviewLabel, metrologyStatusLabel } = require('../web/error-copy.js');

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

test('preserves clear local validation messages', () => {
  assert.equal(
    friendlyErrorMessage(new Error('Zvolte jednotky skenu nebo zadejte známý rozměr.')),
    'Zvolte jednotky skenu nebo zadejte známý rozměr.',
  );
});

test('explains checksum failures without exposing internal error codes', () => {
  const error = new Error('DOWNLOAD_CHECKSUM_MISMATCH');
  error.code = 'DOWNLOAD_CHECKSUM_MISMATCH';
  const message = friendlyErrorMessage(error);

  assert.match(message, /neodpovídá uloženému výstupu/);
  assert.match(message, /nebyl uložen/);
  assert.doesNotMatch(message, /DOWNLOAD_CHECKSUM_MISMATCH/);
});
