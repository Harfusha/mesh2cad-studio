"""Actual Chromium browser E2E test for AI Assistant and OpenCode UI integration (§32–33)."""
from __future__ import annotations
import os, socket, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from conftest import ROOT, find_chrome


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
                page.goto(f"http://127.0.0.1:{port}/studio/")

                # 1. Session security is handled by the app; users never enter a local token.
                assert page.locator("#token").count() == 0
                page.locator("#advanced-tools-section > summary").click()
                page.locator("#create").click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")

                # Empty repair must ask for dimensions instead of inventing a default part.
                page.locator("#ai-repair-btn").click()
                page.wait_for_function("document.querySelector('#ai-report').textContent.includes('Nejdřív zadejte')")
                assert "repaired_parameters" not in page.locator("#ai-report").inner_text()

                # 2. Check AI & OpenCode status
                page.locator("#ai-check-status").click()
                page.wait_for_function("document.querySelector('#ai-status-badge').textContent.includes('Model:')")
                badge_text = page.locator("#ai-status-badge").inner_text()
                assert "Připojení agenta neověřeno" in badge_text
                assert "MCP nástrojů" in badge_text
                assert "nelze ověřit" in page.locator("#ai-report").inner_text()
                assert page.locator("#ai-model-list option").count() >= 3

                # 3. Enter natural language intent
                page.locator("#ai-intent-text").fill("Souosé pouzdro vnější r=16, vnitřní r=6, výška 20")
                page.locator("#ai-interpret-btn").click()
                page.wait_for_function("document.querySelector('#analysis-family').value==='COAXIAL_THROUGH_BORE_SLEEVE'")
                page.wait_for_function("document.querySelector('#value-outer_radius')!==null")

                assert page.locator("#value-outer_radius").input_value() == "16"
                assert page.locator("#value-bore_radius").input_value() == "6"
                assert page.locator("#value-height").input_value() == "20"
                assert "COAXIAL_THROUGH_BORE_SLEEVE" in page.locator("#ai-report").inner_text()

                # 4. Trigger AI parameter repair
                page.locator("#value-bore_radius").fill("16")  # bore >= outer
                page.locator("#ai-repair-btn").click()
                page.wait_for_function("document.querySelector('#ai-report').textContent.includes('corrections_made')")
                assert float(page.locator("#value-bore_radius").input_value()) < 16.0

                # 5. Check UI elements and footer
                assert page.locator("#cad-view-load").count() == 1
                footer_text = page.locator("footer").inner_text()
                assert "Scan2CAD Studio" in footer_text
                assert "Každý model před použitím zkontrolujte." in footer_text
                assert "Připojení agenta neověřeno" in page.locator("#ai-status-badge").inner_text()

                browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
