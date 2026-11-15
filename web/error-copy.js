(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Scan2CADErrorCopy = api;
})(typeof globalThis !== 'undefined' ? globalThis : null, function () {
  const CODE_MESSAGES = {
    UNSAFE_FILENAME: 'Název souboru není podporovaný. Přejmenujte ho a zkuste nahrání znovu.',
    UNSUPPORTED_SCAN_TYPE: 'Tento typ souboru zatím nepodporujeme. Vyberte PLY, OBJ nebo STL.',
    FILE_SIZE_LIMIT: 'Sken je příliš velký. Zkuste export s menším počtem bodů.',
    EMPTY_SCAN: 'Soubor je prázdný. Vyberte jiný sken.',
    UNAUTHORIZED: 'Přístup k pracovní relaci vypršel. Obnovte stránku a zkuste to znovu.',
    REQUEST_VALIDATION_FAILED: 'Některé údaje nejsou platné. Zkontrolujte je a zkuste to znovu.',
    CALIBRATION_CONFIRMATION_REQUIRED: 'Potvrďte měřítko podle ověřené jednotky nebo známého rozměru.',
    SHARED_SCALE_CONFIRMATION_REQUIRED: 'Potvrďte sdílení měřítka před kalibrací nových skenů.',
    SHARED_SCALE_SOURCE_NOT_CONFIRMED_SCAN: 'Sdílet lze jen měřítko již potvrzeného skenu v tomto projektu.',
    SHARED_SCALE_SOURCE_MUST_BE_DIFFERENT_ASSET: 'Jako zdroj měřítka vyberte jiný sken než nový sken.',
    APPROXIMATE_REFERENCE_IS_NOT_CALIBRATION: 'Přibližný rozměr není kalibrace. Použijte fyzicky ověřenou referenci.',
    CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED: 'Sken už má uložené měřítko. Pro změnu nahrajte původní sken znovu.',
    CALIBRATION_REFERENCE_CONFLICT: 'Zadané rozměry si odporují. Ověřte reference a zkuste to znovu.',
    OPEN_SURFACE: 'Sken má otevřená místa. Doplňte sken zakrytých částí nebo nejprve zkontrolujte a opravte povrch.',
    SURFACE_TOPOLOGY_REQUIRED: 'Sken obsahuje pouze body. Nahrajte také povrchovou síť ve formátu STL, OBJ nebo PLY.',
    SIMPLIFICATION_DEVIATION_TOO_HIGH: 'I při maximálním bezpečném detailu zůstává odhad zjednodušení příliš velký. Přidejte překrývající se sken, nebo pokračujte s kandidátem jako otevřeným povrchem.',
    INVALID_GEOMETRY: 'Model se nepodařilo ověřit jako těleso. Zkontrolujte sken nebo doplňte další podklad.',
    MISSING_SCALE: 'Před pokračováním zadejte nebo potvrďte měřítko skenu.',
    UNKNOWN_GEOMETRY: 'Tvar skenu obsahuje neznámé nebo zakryté části; model vyžaduje revizi.',
    UNITS_NOT_DECLARED: 'Jednotky skenu nebyly deklarovány. Zvolte milimetry nebo zadejte referenční rozměr.',
    PHOTO_REVIEW_REQUIRED: 'Fotografie slouží jako vizuální podklad k revizi; nepotvrzený odhad nemění geometrii.',
    POSE_CONFIRMATION_REQUIRED: 'Polohu kamery je nutné nejprve zkontrolovat a potvrdit.',
    MODEL_IDENTITY_MISMATCH: 'Běžící AI server neposkytuje požadovaný model. Použijte správný model z katalogu.',
    DOWNLOAD_CHECKSUM_MISSING: 'Stažení zastaveno: k souboru chybí ověřovací údaj. Obnovte seznam výstupů a zkuste to znovu.',
    DOWNLOAD_CHECKSUM_INVALID: 'Stažení zastaveno: ověřovací údaj souboru není platný. Obnovte seznam výstupů a zkuste to znovu.',
    DOWNLOAD_CHECKSUM_MISMATCH: 'Stažený soubor neodpovídá uloženému výstupu. Soubor nebyl uložen; obnovte seznam a zkuste to znovu.',
    DOWNLOAD_CHECK_UNAVAILABLE: 'Soubor nelze bezpečně ověřit v tomto prohlížeči. Obnovte stránku a zkuste to znovu.',
  };

  function errorCode(error) {
    const data = error && error.data;
    const candidates = [error?.code, data?.error?.code, data?.detail?.code, data?.code, data?.detail, data?.error];
    for (const value of candidates) {
      if (typeof value === 'string' && /^[A-Z][A-Z0-9_]{1,100}$/.test(value)) return value;
    }
    return '';
  }

  function friendlyErrorMessage(error) {
    const code = errorCode(error);
    if (CODE_MESSAGES[code]) return CODE_MESSAGES[code];

    const detail = error?.data?.detail;
    if (typeof detail === 'string' && /Smart reconstruction requires PyTorch/i.test(detail)) {
      return 'Tvorba modelu teď není dostupná. Sken zůstává bezpečně uložený a můžete ho dál prohlížet.';
    }

    const status = Number(error?.status || 0);
    if (status === 401) return CODE_MESSAGES.UNAUTHORIZED;
    if (status === 409) return 'Projekt se mezitím změnil. Obnovte data a zkuste poslední krok znovu.';
    if (status === 413) return CODE_MESSAGES.FILE_SIZE_LIMIT;
    if (status === 422) return 'Soubor se nepodařilo přečíst. Ověřte, že jde o platný PLY, OBJ nebo STL.';
    if (status >= 500) return 'Zpracování se nepodařilo. Zkuste akci znovu.';

    const message = String(error?.message || error || '').trim();
    if (/failed to fetch|networkerror|load failed/i.test(message)) {
      return 'Spojení s místním serverem se přerušilo. Zkontrolujte, zda Scan2CAD běží, a zkuste to znovu.';
    }
    if (message && !/^(?:HTTP\s+\d|\{.*\}|[A-Z][A-Z0-9_]{2,})/.test(message)) return message;
    return 'Nepodařilo se dokončit tento krok. Zkuste to znovu.';
  }

  function cleaningConfirmationOutcome(result) {
    const verified = result?.validation?.status === 'VALID' ||
      (result?.validation?.status === 'OPEN_SURFACE' &&
       (result.validation.brep_valid === true || result.validation.step_roundtrip_valid === true));
    const valid = result?.status === 'REVIEW_REQUIRED' && !!result.candidate_id && verified && !!result.artifacts?.['model.step']?.id;
    if (valid && result.validation.status === 'OPEN_SURFACE') return {valid: true,
      message: 'Kandidát je otevřený povrch, nikoli uzavřené těleso. Chybějící místa zůstávají neznámá.'};
    if (valid) return {valid: true, message: 'Nový kandidát prošel kontrolou geometrie. Zakrytá místa zůstávají neznámá; rozměry ověřte samostatně.'};
    if (result?.reason === 'SURFACE_TOPOLOGY_REQUIRED') return {valid: false,
      message: 'Model zatím nelze bezpečně vytvořit. Doplňte sken chybějícího povrchu; návrh zůstává k dispozici.'};
    return {valid: false, message: typeof result?.question === 'string' && result.question.trim()
      ? result.question : 'Model se nepodařilo bezpečně ověřit. Zkontrolujte návrh nebo doplňte podklad.'};
  }

  function cleaningScoreLabel(score) {
    return typeof score === 'number' && Number.isFinite(score) && score >= 0 && score <= 1
      ? `Orientační skóre shody: ${Math.round(score * 100)} %`
      : 'Orientační skóre shody: neurčeno';
  }

  function metrologyStatusLabel(metrology) {
    const grade = metrology?.metrological_grade;
    if (metrology?.calibrated === true && metrology?.certified === true) {
      const labels = {
        ISO_10360_PRECISION_GRADE_A: 'Velmi vysoká shoda · A',
        ISO_10360_STANDARD_GRADE_B: 'Vysoká shoda · B',
        WORKSHOP_TOLERANCE_GRADE_C: 'Dílenská přesnost · C',
        ROUGH_SCAN_GRADE_D: 'Hrubý sken · D',
        'Grade A': 'Velmi vysoká shoda · A',
        'Grade B': 'Vysoká shoda · B',
      };
      return labels[grade] || (grade ? 'Vyhodnocení vyžaduje kontrolu' : 'Neověřeno');
    }
    return typeof metrology?.rms_deviation_mm === 'number' && Number.isFinite(metrology.rms_deviation_mm)
      ? 'Orientační odhad · bez ověřeného měřicího protokolu'
      : 'Neověřeno';
  }

  function candidateResultCopy(candidate) {
    const validation = candidate?.validation || {};
    const solidCount = Number.isInteger(validation.solid_count) ? validation.solid_count
      : Number.isInteger(validation.solids_count) ? validation.solids_count : null;
    const openSurface = validation.status === 'OPEN_SURFACE' || solidCount === 0;
    if (!openSurface) return {
      state: 'candidate',
      title: 'Model připraven ke kontrole',
      description: 'Výstup je kandidát. Kvalitu geometrie a rozměry zkontrolujte; tento přehled není certifikace ani výrobní schválení.',
    };
    const unknown = [
      ...(Array.isArray(candidate?.unknown_regions) ? candidate.unknown_regions : []),
      ...(Array.isArray(validation.unknown_regions) ? validation.unknown_regions : []),
      ...(Array.isArray(candidate?.lineage?.unknown_regions) ? candidate.lineage.unknown_regions : []),
    ];
    const qualityReview = validation.simplification_quality_review || candidate?.simplification_quality_review;
    const qualityWarning = qualityReview?.status === 'REVIEW_REQUIRED'
      ? ' Odhad odchylky překročil limit zjednodušení. Zkontrolujte náhled před použitím.' : '';
    const removedOrOccluded = unknown.some(region => region?.reason === 'REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN');
    const count = solidCount === null ? '' : ` · ${solidCount} uzavřených těles`;
    return {
      state: 'open_surface',
      title: `Otevřený povrch${count}`,
      description: removedOrOccluded
        ? 'Jde o otevřený povrch, ne uzavřené těleso. Odstraněná nebo zakrytá oblast zůstává neznámá.' + qualityWarning
        : 'Jde o otevřený povrch, ne uzavřené těleso. Chybějící místa zůstávají neznámá.' + qualityWarning,
    };
  }

  function candidateSourceAssetId(candidate, projectAssets = []) {
    const lineage = candidate?.lineage || {};
    if (typeof lineage.source_asset_id === 'string' && lineage.source_asset_id) return lineage.source_asset_id;
    const source = Array.isArray(lineage.source_assets) ? lineage.source_assets[0] : null;
    if (typeof source?.asset_id === 'string' && source.asset_id) return source.asset_id;
    return Array.isArray(projectAssets) && projectAssets.length === 1 && typeof projectAssets[0]?.asset_id === 'string'
      ? projectAssets[0].asset_id : '';
  }

  function savedCandidateValidation(candidate) {
    const validation = candidate?.validation;
    if (validation?.step_roundtrip_valid !== true && validation?.brep_valid !== true) return null;
    if (validation.status === 'VALID') return validation;
    const solidCount = Number.isInteger(validation.solid_count) ? validation.solid_count : validation.solids_count;
    return validation.status === 'OPEN_SURFACE' && solidCount === 0 ? validation : null;
  }

  function mergeCandidateValidation(storedValidation, verifiedValidation) {
    const stored = storedValidation && typeof storedValidation === 'object' && !Array.isArray(storedValidation)
      ? storedValidation : {};
    const verified = verifiedValidation && typeof verifiedValidation === 'object' && !Array.isArray(verifiedValidation)
      ? verifiedValidation : {};
    return { ...stored, ...verified };
  }

  function fixtureMeshReviewLabel(review) {
    if (review?.status === 'UNAVAILABLE') return ' Náhled ploch nelze bezpečně připravit. Zkuste upravit chráněné oblasti nebo použít jiný sken.';
    if (review?.status !== 'REVIEW_ONLY') return '';
    const cuts = review.after_preview ? ` Nových otevřených hran: ${review.after_preview.new_boundary_edge_count}.` : '';
    const deviation = review.after_preview?.deviation;
    const estimate = deviation?.kind === 'SAMPLED_ESTIMATE' && Number.isFinite(deviation.max_mm)
      ? ` Odhad největší odchylky ze vzorku: ${deviation.max_mm.toLocaleString('cs-CZ',{maximumFractionDigits:4})} mm; nejde o kalibrované měření.` : '';
    return ` Kontrola ploch: ${review.proposed_face_count} možných shod, ${review.uncertain_face_count} nejistých z ${review.face_count}. ` +
      `Chráněno ploch: ${review.protected_face_count || 0}.${cuts}${estimate} ` +
      'Jde o orientační kontrolu; plochy lze použít jen po samostatném potvrzení.';
  }

  function candidateCannotConfirmReason(candidate) {
    if (!candidate) return '';
    const assessment = Object.prototype.hasOwnProperty.call(candidate, 'result_assessment')
      ? candidate.result_assessment : candidate.lineage?.result_assessment;
    if (assessment?.user_confirmed === true) {
      return 'Tento kandidát byl již potvrzen.';
    }
    const validation = candidate?.validation || {};
    const solidCount = Number.isInteger(validation.solid_count) ? validation.solid_count
      : Number.isInteger(validation.solids_count) ? validation.solids_count : null;
    const openSurface = validation.status === 'OPEN_SURFACE' || solidCount === 0 || assessment?.geometry_status === 'OPEN_SURFACE';
    if (openSurface) {
      return 'Proč nelze potvrdit: Model je otevřený povrch, nikoli uzavřené BREP těleso. Pro schválení BREP je nutné doplnit sken zakrytých stran.';
    }
    if (assessment?.geometry_status === 'FAILED' || validation.status === 'INVALID' || validation.brep_valid === false) {
      return 'Proč nelze potvrdit: Geometrie neprošla validací jako platné BREP těleso. Zkontrolujte sken nebo doplňte další podklad.';
    }
    if (assessment?.transport_status !== 'STEP_ROUNDTRIP_VALID' || validation.step_roundtrip_valid === false) {
      return 'Proč nelze potvrdit: Přenosem do formátu STEP a zpět se nepodařilo ověřit shodu geometrie.';
    }
    if (assessment?.validation_status === 'INSUFFICIENT_DATA') {
      return 'Proč nelze potvrdit: Nedostatek metrologických a geometrických dat pro bezpečné schválení.';
    }
    if (assessment && assessment.geometry_status !== 'VALID_BREP') {
      return 'Proč nelze potvrdit: Model dosud nebyl ověřen jako platné uzavřené BREP těleso.';
    }
    return '';
  }

  function scaleContextHelp() {
    return 'Měřítko určuje přepočet jednotek skenu na skutečné milimetry. Zvolte jednotku nastavenou při exportu ze skeneru nebo zadejte ověřený fyzický rozměr. Přibližné odhady nelze použít jako kalibraci.';
  }

  function openSurfaceExplanation() {
    return 'Otevřený povrch znamená, že sken nezachycuje celý objekt ze všech stran nebo má mezery. Vzniklý model představuje povrchovou síť, nikoli plné uzavřené těleso. Zakrytá a chybějící místa zůstávají neznámá a model nelze schválit jako BREP solid pro výrobu.';
  }

  return { friendlyErrorMessage, cleaningConfirmationOutcome, cleaningScoreLabel, fixtureMeshReviewLabel, metrologyStatusLabel, candidateResultCopy, candidateSourceAssetId, savedCandidateValidation, mergeCandidateValidation, candidateCannotConfirmReason, scaleContextHelp, openSurfaceExplanation };
});
