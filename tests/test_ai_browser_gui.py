"""Actual Chromium browser E2E test for AI Assistant and OpenCode UI integration (§32–33)."""
from __future__ import annotations
import os, socket, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from conftest import ROOT, find_chrome, reveal_studio_control
import pytest
pytestmark = pytest.mark.browser


def test_ai_assistant_and_opencode_gui_flow(tmp_path):
    sync = pytest.importorskip("playwright.sync_api")
    browser_exe = find_chrome()
    if not browser_exe:
        pytest.skip("CHROMIUM_NOT_INSTALLED")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    token = "ai-gui-" + ("Y" * 45)
    proc = subprocess.Popen(
        [sys.executable, "-m", "scan2cad_recovery.server", "--data-dir", str(tmp_path / "workspace"), "--port", str(port)],
        env={**os.environ, "SCAN2CAD_SESSION_TOKEN": token, "PYTHONPATH": str(ROOT)},
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=100, trust_env=False) as client:
            for _ in range(90):
                try:
                    if client.get("/health").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.12)
            else:
                raise AssertionError("Uvicorn did not start")

            with sync.sync_playwright() as p:
                browser = p.chromium.launch(
                    executable_path=browser_exe,
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage"],
                )
                page = browser.new_page(accept_downloads=True, viewport={"width": 1250, "height": 950})
                page.set_default_timeout(50_000)
                studio_response = page.goto(f"http://127.0.0.1:{port}/studio/")
                assert studio_response is not None
                headers = studio_response.headers
                csp = headers.get("content-security-policy", "")
                assert "default-src 'self'" in csp
                assert "script-src 'self'" in csp
                assert "object-src 'none'" in csp
                assert "frame-ancestors 'none'" in csp
                assert headers.get("x-content-type-options") == "nosniff"
                assert headers.get("referrer-policy") == "no-referrer"
                session_cookie = next(
                    cookie for cookie in page.context.cookies()
                    if cookie["name"] == "scan2cad_session"
                )
                assert session_cookie["httpOnly"] is True
                assert session_cookie["path"] == "/api/v1"
                assert session_cookie["sameSite"] == "Strict"
                assert "scan2cad_session=" not in page.evaluate("document.cookie")

                # Chat text is rendered as text nodes, including model replies and line breaks.
                rendered = page.evaluate("""async () => {
                    const { appendCopilotMessage } = await import('/studio/dist/safe-render.js');
                    const cases = [
                        {label: 'Uživatel:', message: '<img src=x onerror=alert(1)>\\n<svg onload=alert(2)>'},
                        {label: 'AI:', message: '</div><script>alert(3)</script>\\n[klikni](javascript:alert(4)) **tučně**'},
                    ];
                    return cases.map(({label, message}) => {
                        const host = document.createElement('div');
                        appendCopilotMessage(host, label, message);
                        return {
                            text: host.textContent,
                            activeElements: host.querySelectorAll('a, img, svg, script, iframe, object, style').length,
                            breaks: host.querySelectorAll('br').length,
                        };
                    });
                }""")
                assert rendered == [
                    {
                        "text": "Uživatel: <img src=x onerror=alert(1)><svg onload=alert(2)>",
                        "activeElements": 0,
                        "breaks": 1,
                    },
                    {
                        "text": "AI: </div><script>alert(3)</script>[klikni](javascript:alert(4)) **tučně**",
                        "activeElements": 0,
                        "breaks": 1,
                    },
                ]

                resumed_question = page.evaluate("""async () => {
                    const { mergeCleaningResumeResult } = await import('/studio/dist/cleaning-resume.mjs');
                    const stored = {
                        asset_sha256: 'source-hash',
                        proposal_status: 'NEEDS_CLARIFICATION',
                        mesh_review: {
                            question: 'Chcete upravit rovinu řezu, nebo označit oblast k odebrání?',
                            reason: 'SIMPLIFICATION_DEVIATION_TOO_HIGH',
                        },
                    };
                    const resumed = {
                        status: 'NEEDS_CLARIFICATION', question: null,
                        asset_sha256: 'source-hash', reason: 'SIMPLIFICATION_DEVIATION_TOO_HIGH',
                    };
                    return {
                        restored: mergeCleaningResumeResult(resumed, stored).question,
                        fresh: mergeCleaningResumeResult({status: 'NEEDS_CLARIFICATION', question: 'Jiná aktuální otázka.'}, stored).question,
                        review: mergeCleaningResumeResult({status: 'REVIEW_REQUIRED'}, stored).question ?? null,
                        stale: mergeCleaningResumeResult({...resumed, asset_sha256: 'different-source'}, stored).question ?? null,
                        changedReason: mergeCleaningResumeResult({...resumed, reason: 'OTHER'}, stored).question ?? null,
                        malformed: mergeCleaningResumeResult(null, stored),
                    };
                }""")
                assert resumed_question == {
                    "restored": "Chcete upravit rovinu řezu, nebo označit oblast k odebrání?",
                    "fresh": "Jiná aktuální otázka.",
                    "review": None,
                    "stale": None,
                    "changedReason": None,
                    "malformed": {},
                }

                # 1. Session security is handled by the app; users never enter a local token.
                assert page.locator("#token").count() == 0
                page.locator("#studio-language").select_option("cs")
                page.locator("#projects-overview-name").fill("Browser GUI project")
                page.locator("#projects-overview-create button[type=submit]").click()
                sync.expect(page.locator("#project")).to_contain_text("revize 0")
                page.locator('#studio-primary-nav a[href="#editor-panel"]').click()

                # Studio presents persisted Copilot proposals before confirmation.
                review_card = page.locator("#copilot-change-review")
                assert review_card.count() == 1
                sync.expect(review_card).to_be_hidden()
                page.evaluate("""() => {
                    document.getElementById('wizard-step-4').hidden = false;
                    document.getElementById('wizard-copilot-panel').open = true;
                }""")
                page.locator("#candidate-list").evaluate(
                    "element => element.add(new Option('Testovací kandidát', 'cad-review-parent'))"
                )
                proposal_state = {"number": 0, "preview": None}
                malicious_reply = '</div><img src=x onerror=alert(1)><svg onload=alert(2)></svg><script>alert(3)</script>[klikni](javascript:alert(4)) **tučně**'

                def copilot_proposal(route):
                    proposal_state["number"] += 1
                    number = proposal_state["number"]
                    proposal_state["preview"] = {
                        "status": "PREVIEW",
                        "proposal_id": f"proposal-review-{number}",
                        "proposal_sha256": f"hash-review-{number}",
                        "proposal_revision": 1 if number == 1 else 3,
                        "candidate_id": "cad-review-current" if number > 2 else "cad-review-parent",
                        "diff": {"thickness": {"before": 5.0, "after": 6.0 + number}},
                        "warnings": ["NOT_BUILT_UNTIL_CONFIRMED"],
                    }
                    route.fulfill(json={
                        "action": "PROPOSAL",
                        "reply": malicious_reply,
                        **proposal_state["preview"],
                        "revision": proposal_state["preview"]["proposal_revision"],
                    })

                def candidate_change(route):
                    request = route.request
                    path = request.url.split("?", 1)[0]
                    if request.method == "GET":
                        route.fulfill(json=proposal_state["preview"])
                    elif path.endswith("/reject"):
                        body = request.post_data_json
                        assert body["proposal_sha256"] == "hash-review-1"
                        assert body["expected_revision"] == 1
                        route.fulfill(json={"status": "DISMISSED", "revision": 2})
                    elif path.endswith("/confirm"):
                        body = request.post_data_json
                        if body["proposal_sha256"] == "hash-review-2":
                            assert body["expected_revision"] == 3
                            route.fulfill(status=409, json={"detail": "CANDIDATE_CHANGE_PROPOSAL_STALE"})
                            return
                        assert body == {
                            "candidate_id": "cad-review-current",
                            "expected_revision": 3,
                            "proposal_sha256": "hash-review-3",
                            "confirmed": True,
                        }
                        route.fulfill(json={
                            "status": "CONFIRMED",
                            "candidate_id": "cad-review-confirmed",
                            "revision": 4,
                            "artifacts": {},
                            "validation": {},
                        })
                    else:
                        raise AssertionError(f"Unexpected candidate change method: {request.method}")

                page.route("**/ai/copilot-tune", copilot_proposal)
                page.route("**/candidate-changes/**", candidate_change)
                page.route(
                    "**/cad/candidates/cad-review-confirmed/preview",
                    lambda route: route.fulfill(json={"status": "PREVIEW"}),
                )
                page.route(
                    "**/cad/candidates/cad-review-confirmed/validate",
                    lambda route: route.fulfill(json={"status": "VALID", "result_assessment": {"geometry_status": "VALID_BREP"}}),
                )
                page.route(
                    "**/cad/candidates/cad-review-confirmed",
                    lambda route: route.fulfill(json={
                        "candidate_id": "cad-review-confirmed",
                        "revision": 4,
                        "source_asset_name": "bracket-scan.stl",
                        "cad_ir": {"family": "PLATE_FOUR_HOLES", "parameters": {
                            key: {"value": value} for key, value in {
                                "length": 80, "width": 40, "thickness": 9,
                                "hole_diameter": 6, "pitch_x": 50, "pitch_y": 20,
                            }.items()
                        }},
                        "validation": {"status": "VALID"},
                        "artifacts": {"model.step": {"id": "candidate-step", "sha256": "step-hash"}},
                    }),
                )
                page.route(
                    "**/cad/candidates",
                    lambda route: route.fulfill(json=[
                        {"candidate_id": "cad-review-parent"},
                        {"candidate_id": "cad-review-current"},
                        {"candidate_id": "cad-review-confirmed"},
                    ]),
                )

                page.locator("#copilot-input").fill("Změň tloušťku")
                page.locator("#copilot-send-btn").click()
                sync.expect(review_card).to_be_visible()
                assistant_message = page.locator(".copilot-message-assistant").last
                assert malicious_reply in assistant_message.evaluate("element => element.textContent")
                assert assistant_message.locator("img, svg, script, a, iframe, object, style").count() == 0
                sync.expect(page.locator("#copilot-change-diff")).to_contain_text("thickness: 5 → 7")
                page.locator("#copilot-change-reject").click()
                sync.expect(review_card).to_be_hidden()

                page.locator("#copilot-input").fill("Změň tloušťku znovu")
                page.locator("#copilot-send-btn").click()
                sync.expect(review_card).to_be_visible()
                page.locator("#copilot-change-confirm").click()
                sync.expect(page.locator("#copilot-change-warning")).to_contain_text("zastaral")
                page.locator("#copilot-change-refresh").click()
                page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
                reveal_studio_control(page, "#candidate-list")
                page.locator("#candidate-list").select_option("cad-review-current")
                page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
                sync.expect(page.locator("#copilot-change-rebase")).to_be_enabled()
                page.locator("#copilot-change-rebase").click()
                sync.expect(page.locator("#copilot-change-diff")).to_contain_text("thickness: 5 → 9")
                page.locator("#copilot-change-confirm").click()
                sync.expect(review_card).to_be_hidden()
                sync.expect(page.locator("#candidate-list")).to_have_value("cad-review-confirmed")
                sync.expect(page.locator("#edit-thickness")).to_have_value("9")
                sync.expect(page.locator("#wizard-model-identity")).to_be_visible()
                sync.expect(page.locator("#wizard-model-identity")).to_contain_text("bracket-scan.stl")
                sync.expect(page.locator("#wizard-model-identity")).to_contain_text("v")
                quality = page.locator("#wizard-success-banner").bounding_box()
                export = page.locator("#wizard-downloads-grid button.is-primary").bounding_box()
                assert quality["y"] + quality["height"] < export["y"]

                # Empty repair must ask for dimensions instead of inventing a default part.
                page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
                reveal_studio_control(page, "#ai-repair-btn")
                page.locator("#ai-repair-btn").click()
                sync.expect(page.locator("#ai-report")).to_contain_text("Nejdřív zadejte")
                assert "repaired_parameters" not in page.locator("#ai-report").inner_text()

                # 2. Check AI & OpenCode status
                # Keep this UI contract independent from whether local Ollama is
                # installed/running on the browser-test host.
                page.route(
                    "**/ai/models",
                    lambda route: route.fulfill(json={
                        "models": [
                            {"model_id": "qwen2.5-coder-7b-local", "runtime": "ollama"},
                            {"model_id": "qwen3.5-9b-smart-local", "runtime": "ollama"},
                            {"model_id": "deterministic-rule-engine", "runtime": "rule-fallback"},
                        ],
                        "active_model": "deterministic-rule-engine",
                        "ollama_probe": {"online": False},
                        "vram_budget": {
                            "device_name": "Test GPU",
                            "total_vram_mb": 0,
                            "gui_reserve_mb": 0,
                            "usable_budget_mb": 0,
                        },
                    }),
                )
                page.route(
                    "**/mcp/status",
                    lambda route: route.fulfill(json={
                        "status": "SERVER_TOOLS_AVAILABLE",
                        "client_connection": "NOT_CHECKED",
                        "tools_count": 87,
                        "offline_mode": True,
                    }),
                )
                page.locator("#ai-check-status").click()
                sync.expect(page.locator("#ai-status-badge")).to_contain_text("Model:")
                badge_text = page.locator("#ai-status-badge").inner_text()
                assert "Ollama není dostupná" in badge_text
                assert "Připojení agenta neověřeno" in badge_text
                assert "MCP nástrojů" in badge_text
                assert "nelze ověřit" in page.locator("#ai-report").inner_text()
                assert page.locator("#ai-model-list li").count() >= 3

                # 3. Enter natural language intent
                reveal_studio_control(page, "#ai-intent-text").fill("Souosé pouzdro vnější r=16, vnitřní r=6, výška 20")
                page.locator("#ai-interpret-btn").click()
                sync.expect(page.locator("#analysis-family")).to_have_value("COAXIAL_THROUGH_BORE_SLEEVE")
                sync.expect(page.locator("#value-outer_radius")).to_have_count(1)

                assert page.locator("#value-outer_radius").input_value() == "16"
                assert page.locator("#value-bore_radius").input_value() == "6"
                assert page.locator("#value-height").input_value() == "20"
                assert "COAXIAL_THROUGH_BORE_SLEEVE" in page.locator("#ai-report").inner_text()

                # 4. Trigger AI parameter repair
                reveal_studio_control(page, "#value-bore_radius")
                page.locator("#value-bore_radius").fill("16")  # bore >= outer
                reveal_studio_control(page, "#ai-repair-btn")
                page.locator("#ai-repair-btn").click()
                sync.expect(page.locator("#ai-report")).to_contain_text("corrections_made")
                assert float(page.locator("#value-bore_radius").input_value()) < 16.0

                # 5. Check UI elements and footer
                assert page.locator("#cad-view-load").count() == 1
                footer_text = page.locator("footer").inner_text()
                assert "Scan2CAD Studio" in footer_text
                assert "Projekty se ukládají do tohoto počítače" in footer_text
                assert "Připojení agenta neověřeno" in page.locator("#ai-status-badge").inner_text()

                browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
