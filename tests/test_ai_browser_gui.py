"""Actual Chromium browser E2E test for AI Assistant and OpenCode UI integration (§32–33)."""
from __future__ import annotations
import base64, os, socket, subprocess, sys, time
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

            html = (ROOT / "web/index.html").read_text(encoding="utf-8").replace('<script src="/studio/app.js"></script>', '').replace('<script src="/studio/viewer.js"></script>', '')
            js = (ROOT / "web/app.js").read_text(encoding="utf-8")
            viewer = (ROOT / "web/viewer.js").read_text(encoding="utf-8")

            def bridge(req):
                raw = base64.b64decode(req["data"]) if req.get("data") else None
                result = client.request(req.get("method", "GET"), req["url"], content=raw, headers=req.get("headers") or {})
                return {
                    "status": result.status_code,
                    "headers": {"content-type": result.headers.get("content-type", "application/json")},
                    "data": base64.b64encode(result.content).decode(),
                }

            shim = """window.fetch=async (path,opts={})=>{
              const body=opts.body;let raw='';if(body){const bytes=body instanceof ArrayBuffer?new Uint8Array(body):
              new TextEncoder().encode(typeof body==='string'?body:String(body));
              for(let i=0;i<bytes.length;i+=10000)raw+=String.fromCharCode(...bytes.subarray(i,i+10000));}
              const d=await window.bridgeFetch({url:path,method:opts.method||'GET',headers:opts.headers||{},data:raw?btoa(raw):''});
              return new Response(Uint8Array.from(atob(d.data),c=>c.charCodeAt(0)),
               {status:d.status,headers:d.headers});};"""

            with sync.sync_playwright() as p:
                browser = p.chromium.launch(
                    executable_path=browser_exe,
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage"],
                )
                page = browser.new_page(accept_downloads=True, viewport={"width": 1250, "height": 950})
                page.set_default_timeout(50_000)
                page.expose_function("bridgeFetch", bridge)
                page.set_content(html)
                page.add_script_tag(content=viewer)
                page.add_script_tag(content=shim)
                page.add_script_tag(content=js)

                # 1. Fill token and create project
                page.locator("#token").fill(token)
                page.locator("#create").click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")

                # 2. Check AI & OpenCode status
                page.locator("#ai-check-status").click()
                page.wait_for_function("document.querySelector('#ai-status-badge').textContent.includes('Model:')")
                badge_text = page.locator("#ai-status-badge").inner_text()
                assert "OpenCode" in badge_text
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
                assert "Scan2CAD Studio v0.6.0" in footer_text
                assert "OpenCode FastMCP & Lokální AI integrovány" in footer_text

                browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
