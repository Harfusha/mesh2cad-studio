"""Actual Chromium browser E2E test for Constraint Engine and CAD Compiler UI (§21, §24)."""
from __future__ import annotations
import os, socket, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from conftest import ROOT, find_chrome, wait_for_browser_condition, create_project_in_browser, reveal_studio_control
import pytest
pytestmark = pytest.mark.browser


def test_constraint_and_compiler_browser_gui_flow(tmp_path: Path) -> None:
    sync = pytest.importorskip("playwright.sync_api")
    browser_exe = find_chrome()
    if not browser_exe:
        pytest.skip("CHROMIUM_NOT_INSTALLED")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    token = "const-gui-" + ("Z" * 45)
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
                page.locator("#studio-language").select_option("cs")

                # 1. Session security is handled by the app; users never enter a local token.
                assert page.locator("#token").count() == 0
                create_project_in_browser(page)
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 0')")

                # 2. Add constraint via UI
                reveal_studio_control(page, "#const-target")
                page.locator("#const-target").fill("length")
                page.locator("#const-val").fill("105.0")
                page.locator("#const-add").click()
                wait_for_browser_condition(page, "document.querySelector('#const-report').textContent.includes('length')")
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 1')")

                # 3. List constraints
                page.locator("#const-list").click()
                wait_for_browser_condition(page, "document.querySelector('#const-report').textContent.includes('105')")

                # 4. Solve constraints
                page.locator("#const-solve").click()
                wait_for_browser_condition(page, "document.querySelector('#const-report').textContent.includes('CONSTRAINTS_SATISFIED')")

                # 5. Compile CAD IR via UI
                reveal_studio_control(page, "#compiler-confirm")
                page.locator("#compiler-confirm").check()
                page.locator("#compiler-build").click()
                wait_for_browser_condition(page, "document.querySelector('#compiler-downloads a') !== null")
                assert page.locator("#compiler-downloads a").count() >= 1
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")

                browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
