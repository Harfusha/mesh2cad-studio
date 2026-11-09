"""Actual Chromium browser E2E test for Constraint Engine and CAD Compiler UI (§21, §24)."""
from __future__ import annotations
import base64, os, socket, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from conftest import ROOT, find_chrome


def test_constraint_and_compiler_browser_gui_flow(tmp_path):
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

            html = client.get("/studio/").text.replace('<script src="/studio/app.js"></script>', '').replace('<script src="/studio/viewer.js"></script>', '')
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
                page.locator("#advanced-tools-section > summary").click()
                page.add_script_tag(content=viewer)
                page.add_script_tag(content=shim)
                page.add_script_tag(content=js)

                # 1. Session security is handled by the app; users never enter a local token.
                assert page.locator("#token").count() == 0
                page.locator("#create").click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")

                # 2. Add constraint via UI
                page.locator("#const-target").fill("length")
                page.locator("#const-val").fill("105.0")
                page.locator("#const-add").click()
                page.wait_for_function("document.querySelector('#const-report').textContent.includes('length')")

                # 3. List constraints
                page.locator("#const-list").click()
                page.wait_for_function("document.querySelector('#const-report').textContent.includes('105')")

                # 4. Solve constraints
                page.locator("#const-solve").click()
                page.wait_for_function("document.querySelector('#const-report').textContent.includes('CONSTRAINTS_SATISFIED')")

                # 5. Compile CAD IR via UI
                page.locator("#cad-compiler-panel > summary").click()
                page.locator("#compiler-confirm").check()
                page.locator("#compiler-build").click()
                page.wait_for_function("document.querySelector('#compiler-downloads a') !== null")
                assert page.locator("#compiler-downloads a").count() >= 1
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 1')")

                browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
