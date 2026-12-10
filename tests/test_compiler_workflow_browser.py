"""Compile, download and reopen a real custom CAD model through the desktop UI."""
from __future__ import annotations

import hashlib
import json

import pytest

from conftest import reveal_studio_control
from test_guided_studio_browser import capture_evidence, create_project, guided_page, upload_scan

pytestmark = pytest.mark.browser


BOX_DEFINITION = {
    "schema_version": 1,
    "units": "mm",
    "parameters": {"length": 60, "width": 40, "height": 8},
    "features": [{
        "id": "box",
        "operation": "EXTRUDED_RECTANGLE",
        "parameters": {"length": "length", "width": "width", "height": "height"},
    }],
    "result_feature_id": "box",
}


def test_custom_definition_downloads_real_step_and_reopens_without_an_unrelated_scan(guided_page, tmp_path):
    """No compiler, artifact, validation or preview responses are mocked."""
    import cadquery as cq

    page, client, errors = guided_page
    create_project(page, "Parametric spacer")
    # A lone project scan must not become this scan-independent model's source.
    upload_scan(page)
    page.wait_for_function("() => window.scan2cadViewer.displayedCount > 0")
    original = page.evaluate("({ project: state.project.id, asset: state.asset.asset_id })")
    studio_url = page.url.split("/studio/")[0] + "/studio/"
    compile_requests = []
    page.on("request", lambda request: compile_requests.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith("/cad/compile") else None)

    page.keyboard.press("Control+k")
    page.locator("#studio-tool-query").fill("CAD definition")
    page.locator('[data-tool-id="definition"]').click()
    definition = page.locator("#compiler-ir-json")
    assert definition.is_visible()
    assert definition.evaluate("el => el === document.activeElement")
    definition.fill(json.dumps(BOX_DEFINITION, indent=2))
    assert not page.locator("#compiler-confirm").is_checked()
    page.locator("#compiler-build").click()
    page.locator('#workflow-feedback[data-kind="error"]').wait_for(state="visible")
    assert compile_requests == [], "The UI must require explicit confirmation before compiling"

    page.locator("#compiler-confirm").check()
    with page.expect_response(
        lambda response: response.request.method == "POST" and response.url.endswith("/cad/compile"),
        timeout=90_000,
    ) as compilation:
        page.locator("#compiler-build").click()
    response = compilation.value
    assert response.status == 201, response.text()
    compiled = response.json()
    candidate_id = compiled["candidate_id"]
    assert len(compile_requests) == 1
    assert compile_requests[0]["user_confirmed"] is True
    assert compile_requests[0]["cad_ir"] == BOX_DEFINITION
    assert compiled["validation"]["brep_valid"] is True
    assert compiled["validation"]["step_roundtrip_valid"] is True
    assert compiled["validation"]["not_metrological_certification"] is True
    assert compiled.get("live_metrology") is None
    assert not page.locator("#compiler-confirm").is_checked()

    step_meta = compiled["artifacts"]["model.step"]
    step_link = page.locator("#compiler-downloads a").filter(has_text="model.step")
    step_link.wait_for(state="visible")
    assert step_link.get_attribute("href") == step_meta["url"], "Use the server's artifact URL without duplicating its API prefix"
    with page.expect_download() as download:
        step_link.click()
    artifact = tmp_path / "compiled-spacer.step"
    download.value.save_as(artifact)
    assert hashlib.sha256(artifact.read_bytes()).hexdigest() == step_meta["sha256"]
    assert "ISO-10303-21" in artifact.read_text(errors="replace")
    shape = cq.importers.importStep(str(artifact)).val()
    assert shape.isValid() and len(shape.Solids()) == 1
    assert shape.Volume() == pytest.approx(60 * 40 * 8, abs=0.001)

    saved_response = client.get(f"/api/v1/projects/{original['project']}/cad/candidates/{candidate_id}")
    assert saved_response.status_code == 200, saved_response.text
    saved = saved_response.json()
    assert saved["cad_ir"] == BOX_DEFINITION
    assert saved["lineage"]["engine"] == "CAD_IR_COMPILER_V1"
    assert saved["lineage"]["source_frame_id"] == "PARAMETRIC_INPUT"
    assert saved["lineage"]["status"] == "CANDIDATE_REQUIRES_REVIEW"
    assert saved["lineage"]["user_confirmed"] is False
    assert not saved["lineage"].get("source_asset_id")
    assert not saved["lineage"].get("source_sha256")
    assert saved.get("result_assessment") is None

    # Review the saved result through the visible action. This must replace the
    # previously displayed scan and must not perform a second compilation.
    review_mutations = []
    initial_preview_requests = []
    page.on("request", lambda request: review_mutations.append(request.url)
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and not request.url.endswith("/studio/stage") else None)
    page.on("request", lambda request: initial_preview_requests.append(request.url)
            if request.method == "GET" and "/preview" in request.url else None)
    with page.expect_response(
        lambda response: response.request.method == "GET" and response.url.endswith(f"/cad/candidates/{candidate_id}/validate"),
        timeout=30_000,
    ) as initial_validation:
        page.locator("#compiler-review-model").click()
    assert initial_validation.value.status == 200
    page.locator("#wizard-step-4").wait_for(state="visible")
    page.wait_for_function("() => !document.querySelector('#viewer-mode-model').disabled && document.querySelector('#viewer-preview-feedback').hidden")
    assert page.evaluate("state.candidate.candidate_id") == candidate_id
    assert page.locator("#viewer-mode-model").get_attribute("aria-pressed") == "true"
    assert page.locator("#viewer-mode-scan").is_disabled()
    assert page.locator("#viewer-mode-compare").is_disabled()
    assert page.locator("#candidate-confirm").evaluate("el => el.hidden") is True
    assert page.evaluate("window.scan2cadViewer.displayedCount") == 0
    assert page.evaluate("window.scan2cadViewer.cadCount") > 0
    assert any(url.endswith(f"/cad/candidates/{candidate_id}/preview") for url in initial_preview_requests)
    assert not any(f"/assets/{original['asset']}/preview" in url for url in initial_preview_requests)
    assert review_mutations == []

    # A new DOM must reconstruct this state from saved data, not the compile response.
    reopened_context = page.context.browser.new_context(
        viewport={"width": 1366, "height": 768},
        storage_state=page.context.storage_state(),
    )
    reopened = reopened_context.new_page()
    reopened.set_default_timeout(10_000)
    reopened.on("pageerror", lambda error: errors.append(str(error)))
    preview_requests = []
    reopened.on("request", lambda request: preview_requests.append(request.url)
                if request.method == "GET" and "/preview" in request.url else None)
    page.close()
    reopened.goto(studio_url, wait_until="networkidle")
    reopened.locator(f'.projects-overview-card[data-project-id="{original["project"]}"]').get_by_role("button").click()
    reopened.locator('[data-resume-target="wizard-model-select"]').click()
    reopened.locator("#wizard-model-select").select_option(candidate_id)
    with reopened.expect_response(
        lambda response: response.request.method == "GET" and response.url.endswith(f"/cad/candidates/{candidate_id}/validate"),
        timeout=30_000,
    ) as validation_response:
        reopened.locator("#wizard-open-model").click()
    verified_response = validation_response.value
    assert verified_response.status == 200, verified_response.text()
    verified = verified_response.json()
    assert verified["status"] == "VALID"
    assert verified["solid_count"] == 1
    assert verified.get("certified") is False
    assert verified.get("result_assessment") is None
    reopened.locator("#wizard-step-4").wait_for(state="visible")
    reopened.wait_for_function("() => !document.querySelector('#viewer-mode-model').disabled && document.querySelector('#viewer-preview-feedback').hidden")
    assert reopened.locator("#workspace-title").inner_text() == "Parametric spacer"
    assert reopened.evaluate("state.candidate.candidate_id") == candidate_id
    assert reopened.locator("#viewer-mode-model").get_attribute("aria-pressed") == "true"
    assert reopened.locator("#viewer-mode-scan").is_disabled()
    assert reopened.locator("#viewer-mode-compare").is_disabled()
    assert reopened.locator("#candidate-confirm").evaluate("el => el.hidden") is True
    assert reopened.locator("#wizard-open-surface-help").is_hidden()
    assert reopened.evaluate("window.scan2cadViewer.displayedCount") == 0
    assert reopened.evaluate("window.scan2cadViewer.cadCount") > 0
    assert any(url.endswith(f"/cad/candidates/{candidate_id}/preview") for url in preview_requests)
    assert not any(f"/assets/{original['asset']}/preview" in url for url in preview_requests), "An unrelated project scan must never be loaded as compiler evidence"
    assert reopened.locator("#m-stat-grade").text_content() == "Not verified"
    assert reopened.locator("#m-stat-rms").text_content() == "Not measured"
    capture_evidence(reopened, "desktop-review-compiler-en.png")
    reopened.locator("#studio-language").select_option("cs")
    assert reopened.locator("#viewer-mode-model").get_attribute("aria-pressed") == "true"
    assert reopened.locator("#viewer-mode-compare").is_disabled()
    assert reopened.locator("#candidate-confirm").evaluate("el => el.hidden") is True
    capture_evidence(reopened, "desktop-review-compiler-cs.png")
    assert not errors
    reopened_context.close()


@pytest.mark.parametrize("fail_first_saved_read", [False, True], ids=["immediate-review", "saved-read-retry"])
def test_controlled_script_result_replaces_previous_model_evidence(guided_page, fail_first_saved_read):
    """UI transition regression, not an end-to-end script-worker test.

    Only compile-script's POST response is controlled: it references an actual
    IR-compiled candidate. Detail, validation and preview reads use the real API,
    except for the retry case's one explicitly injected detail-read failure.
    """
    page, client, errors = guided_page
    create_project(page, "Script result review")
    upload_scan(page)
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")

    # Begin with a real scan-derived plate, including its real source lineage.
    page.locator("#studio-tool-search").click()
    page.locator("#studio-tool-query").fill("shape")
    page.locator('[data-tool-id="shape"]').click()
    page.locator("#analysis-family").select_option("PLATE_FOUR_HOLES")
    page.locator("#analyze").click()
    page.wait_for_function("() => !!state.proposal")
    reveal_studio_control(page, "#cad-confirm").check()
    with page.expect_response(
        lambda response: response.request.method == "POST" and response.url.endswith("/cad/build"),
        timeout=90_000,
    ) as original_build:
        reveal_studio_control(page, "#build").click()
    assert original_build.value.status == 201, original_build.value.text()
    original_id = original_build.value.json()["candidate_id"]
    page.locator("#workspace-sources-toggle").click()
    page.locator(f'#wizard-model-select option[value="{original_id}"]').wait_for(state="attached")
    page.locator("#wizard-model-select").select_option(original_id)
    page.locator("#wizard-open-model").click()
    page.locator("#wizard-step-4").wait_for(state="visible")
    page.wait_for_function("() => !document.querySelector('#viewer-mode-compare').disabled && document.querySelector('#viewer-preview-feedback').hidden")
    original = page.evaluate("({ project: state.project.id, revision: state.project.revision, asset: state.asset.asset_id, candidate: state.candidate })")
    assert original["candidate"]["lineage"]["source_asset_id"] == original["asset"]
    assert original["candidate"]["result_assessment"] is not None

    # The controlled script response points to genuinely stored, validated CAD.
    compiled_response = client.post(
        f"/api/v1/projects/{original['project']}/cad/compile",
        json={"expected_revision": original["revision"], "cad_ir": BOX_DEFINITION, "user_confirmed": True},
        headers={"Origin": str(client.base_url).rstrip("/")},
    )
    assert compiled_response.status_code == 201, compiled_response.text
    compiled = compiled_response.json()
    candidate_id = compiled["candidate_id"]
    assert candidate_id != original_id
    candidate_path = f"/api/v1/projects/{original['project']}/cad/candidates/{candidate_id}"
    saved = client.get(candidate_path).json()
    assert saved["lineage"]["engine"] == "CAD_IR_COMPILER_V1"

    page.locator("#studio-tool-search").click()
    page.locator("#studio-tool-query").fill("script")
    page.locator('[data-tool-id="exportTools"]').click()
    reveal_studio_control(page, "#hub-code-editor")
    page.wait_for_function("() => document.querySelector('#hub-code-editor').value.length > 0")
    script = "import cadquery as cq\nmodel = cq.Workplane('XY').box(60, 40, 8)\n"
    page.locator("#hub-code-editor").fill(script)

    # Deliberately distinct stale presentation fixture; no persisted evidence is
    # changed or claimed to be certified. Every value must be replaced on review.
    page.evaluate("""() => {
      state.candidate.result_assessment = { ...state.candidate.result_assessment,
        geometry_status: 'VALID_BREP', validation_status: 'VALID',
        transport_status: 'STEP_ROUNDTRIP_VALID', user_confirmed: false };
      document.querySelector('#candidate-confirm').hidden = false;
      const grade = document.querySelector('#m-stat-grade');
      grade.className = 'wizard-metric-status is-trusted';
      grade.textContent = 'Previous measurement fixture';
      document.querySelector('#m-stat-rms').textContent = '0.001 mm';
      document.querySelector('#m-stat-prims').textContent = '99 features';
      const badge = document.querySelector('#hub-code-deviation-badge');
      badge.hidden = false;
      badge.className = 'hub-code-deviation-badge badge-precise';
      badge.textContent = 'Previous measurement fixture';
      const viewer = window.scan2cadViewer;
      viewer.setUnknownRegions([{min:[0,0,0], max:[1,1,1], reason:'previous-model fixture'}]);
      viewer.setGeometryEvidence({schema_version:1, observed_regions:[{triangle_count:1}],
        inferred_regions:[], unknown_regions:[{}], completed_regions:[]});
      viewer.setDeviationHeatmap({points:[[0,0,0]], groups:[[[0,0,0]],[],[],[],[]],
        totalCount:1, maxDeviationMm:0.001});
    }""")
    assert page.locator("#candidate-confirm").evaluate("el => !el.hidden")
    assert page.locator("#m-stat-grade").evaluate("el => el.classList.contains('is-trusted')")
    assert page.locator("#viewer-heatmap-mode").input_value() == "deviation"
    assert page.evaluate("window.scan2cadViewer.displayedCount") > 0

    pending_scripts = []
    mutations = []
    successful_reads = []
    preview_requests = []
    page.on("request", lambda request: mutations.append(request.url)
            if request.method in {"POST", "PUT", "PATCH", "DELETE"} else None)
    page.on("request", lambda request: preview_requests.append(request.url)
            if request.method == "GET" and "/preview" in request.url else None)
    page.on("response", lambda response: successful_reads.append(response.url)
            if response.request.method == "GET" and response.status == 200 else None)
    page.route("**/cad/compile-script", lambda route: pending_scripts.append(route))
    failed_reads = []
    pending_saved_reads = []
    detail_requests = []
    page.on("request", lambda request: detail_requests.append(request.url)
            if request.method == "GET" and request.url.endswith(candidate_path) else None)

    def one_failed_read(route):
        if not failed_reads:
            failed_reads.append(route.request.url)
            route.fulfill(status=503, content_type="application/json", body=json.dumps({"error": {"code": "TEST_SAVED_READ_UNAVAILABLE"}}))
        else:
            # Hold the real retry request at the network boundary, without a
            # timed delay, so busy controls can be observed before continuing.
            pending_saved_reads.append(route)

    if fail_first_saved_read:
        page.route("**" + candidate_path, one_failed_read)
    script_button = page.locator("#hub-compile-script")
    with page.expect_request(lambda request: request.method == "POST" and request.url.endswith("/cad/compile-script")):
        script_button.dblclick()
    assert script_button.is_disabled(), "A pending compilation must disable another submission"
    assert page.locator("#hub-code-editor").evaluate("el => el.readOnly"), "A pending compilation must preserve the submitted script"
    assert len(pending_scripts) == 1, "A real double click must produce only one compilation"
    assert pending_scripts[0].request.post_data_json == {
        "script_code": script, "expected_revision": original["revision"], "user_confirmed": True,
    }
    pending_scripts[0].fulfill(status=201, content_type="application/json", body=json.dumps(compiled))

    if fail_first_saved_read:
        retry = page.locator("#hub-review-script-result")
        retry.wait_for(state="visible")
        assert len(failed_reads) == 1
        assert page.locator("#hub-code-editor").input_value() == script
        assert page.evaluate("state.candidate.candidate_id") == original_id
        assert len(mutations) == 1
        with page.expect_request(lambda request: request.method == "GET" and request.url.endswith(candidate_path)):
            retry.dblclick()
        assert retry.is_disabled()
        assert script_button.is_disabled(), "Reviewing the saved result must block another compilation"
        assert page.locator("#hub-code-editor").evaluate("el => el.readOnly")
        assert len(pending_saved_reads) == 1, "A double click must start only one saved-result retry"
        assert len(detail_requests) == 2, "Only the failed original read and one retry may be requested"
        assert len(mutations) == 1
        pending_saved_reads[0].continue_()

    page.wait_for_function("id => state.candidate?.candidate_id === id && !document.querySelector('#viewer-mode-model').disabled && document.querySelector('#viewer-preview-feedback').hidden && !document.querySelector('#hub-code-editor').readOnly", arg=candidate_id)
    assert page.locator("#hub-code-editor").is_editable()
    assert page.evaluate("state.candidate.lineage") == saved["lineage"]
    assert page.evaluate("state.candidate.cad_ir") == BOX_DEFINITION
    assert page.evaluate("state.candidate.result_assessment") is None
    assert page.locator("#candidate-confirm").evaluate("el => el.hidden")
    assert page.locator("#viewer-mode-model").get_attribute("aria-pressed") == "true"
    assert page.locator("#viewer-mode-scan").is_disabled()
    assert page.locator("#viewer-mode-compare").is_disabled()
    assert page.evaluate("window.scan2cadViewer.displayedCount") == 0
    assert page.evaluate("window.scan2cadViewer.cadCount") > 0
    assert page.evaluate("window.scan2cadViewer.unknownRegionCount") == 0
    assert page.locator("#scan-unknown-regions").evaluate("el => el.childElementCount") == 0
    assert page.locator('#viewer-heatmap-mode option[value="deviation"]').is_disabled()
    assert page.locator("#viewer-heatmap-mode").input_value() != "deviation"
    assert page.locator("#m-stat-grade").text_content() == "Not verified"
    assert page.locator("#m-stat-grade").evaluate("el => !el.classList.contains('is-trusted') && !el.classList.contains('is-estimated')")
    assert page.locator("#m-stat-rms").text_content() == "Not measured"
    assert page.locator("#m-stat-prims").text_content() == "Unknown"
    assert page.locator("#m-stat-volume").text_content().replace(",", "") == "19200 mm³"
    assert page.locator("#hub-code-deviation-badge").evaluate("el => el.hidden && !el.classList.contains('badge-precise')")
    assert page.locator("#hub-code-deviation-badge").text_content() == ""
    assert page.locator("#hub-review-script-result").is_hidden()
    assert all(any(url.endswith(candidate_path + suffix) for url in successful_reads) for suffix in ("", "/validate", "/preview"))
    assert not any(f"/assets/{original['asset']}/preview" in url for url in preview_requests)
    assert len(mutations) == 1 and mutations[0].endswith("/cad/compile-script")
    assert not errors
