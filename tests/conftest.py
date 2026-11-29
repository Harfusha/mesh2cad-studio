from __future__ import annotations
from pathlib import Path
import os, re, time
import pytest, shutil
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app

ROOT=Path(__file__).resolve().parents[1]
PLY=ROOT/'fixtures/synthetic_four_hole_plate.ply'

@pytest.fixture(autouse=True)
def allow_test_input_roots(monkeypatch,tmp_path):
    roots=(ROOT/'fixtures',tmp_path)
    monkeypatch.setenv('SCAN2CAD_ALLOWED_FILE_ROOTS',os.pathsep.join(map(str,roots)))

def _find_system_chrome():
    for name in ('chromium', 'google-chrome', 'chrome', 'msedge'):
        p = shutil.which(name)
        if p: return p
    for path in (
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    ):
        if Path(path).is_file(): return path
    return None


def _find_playwright_chromium():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    try:
        with sync_playwright() as playwright:
            executable = playwright.chromium.executable_path
    except Exception:
        return None
    return executable if Path(executable).is_file() else None


def find_chrome():
    browser = _find_playwright_chromium() or _find_system_chrome()
    if browser is None and os.environ.get('SCAN2CAD_REQUIRE_BROWSER_E2E') == '1':
        raise RuntimeError('CHROMIUM_NOT_INSTALLED')
    return browser

def create_project_in_browser(page, name='Browser E2E project'):
    page.locator('#studio-primary-nav a[href="#projects-overview"]').click()
    page.locator('#projects-overview-name').fill(name)
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator('#editor-panel').wait_for(state='visible')

def open_model_workflow_in_browser(page):
    if not page.locator('#editor-panel').is_visible():
        create_project_in_browser(page)
    page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
    page.locator('#pipeline-wizard').wait_for(state='visible')

def select_saved_project_in_browser(page, project_id):
    selector=page.locator('#wizard-project-select')
    page.locator(f'#wizard-project-select option[value="{project_id}"]').wait_for(state='attached')
    project_name=page.locator(f'#wizard-project-select option[value="{project_id}"]').inner_text()
    page.locator('#projects-overview').wait_for(state='visible')
    page.get_by_role('button',name=f'Otevřít projekt {project_name}').click()
    page.wait_for_function("id => document.querySelector('#project-list').value===id", arg=project_id, timeout=30_000)
    page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
    page.locator('#wizard-saved-projects').wait_for(state='visible')
    projects=page.locator('#wizard-saved-projects')
    if projects.get_attribute('open') is None:
        with page.expect_response(lambda response:response.request.method=='GET' and response.url.endswith('/api/v1/projects')):
            projects.locator('summary').click()
        page.wait_for_function("document.querySelector('#wizard-saved-status').textContent!=='Načítám projekty…'")
    page.locator(f'#wizard-project-select option[value="{project_id}"]').wait_for(state='attached')
    selector.select_option(project_id)
    try:
        page.wait_for_function("id => document.querySelector('#project-list').value===id && document.querySelector('#wizard-scan-select').options.length>1 && !document.querySelector('#wizard-saved-scans').hidden", arg=project_id, timeout=30_000)
    except Exception as error:
        raise AssertionError({'status':page.locator('#wizard-saved-status').inner_text(),
            'project':page.locator('#project').inner_text(),'selected':selector.input_value(),
            'log':page.locator('#log').inner_text()}) from error

def upload_files_in_browser(page, files):
    with page.expect_file_chooser() as chooser:
        page.locator('#wizard-dropzone').click()
    chooser.value.set_files(files)

@pytest.fixture
def fixture_client(tmp_path):
    app=create_app(tmp_path/'workspace',token='T'*48)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'T'*48}) as c:
        yield c,tmp_path/'workspace'


def project_and_import(client):
    p=client.post('/api/v1/projects',json={'name':'Synthetic benchmark'});assert p.status_code==201,p.text
    project_id=p.json()['id']
    upload=client.post(f'/api/v1/projects/{project_id}/upload?expected_revision=0&filename=fixture.ply',
                       content=PLY.read_bytes(),headers={'Content-Type':'application/octet-stream'})
    assert upload.status_code==201,upload.text
    return project_id,upload.json()['asset_id']


def wait_for_browser_condition(page, expression, *, arg=None, timeout=30_000):
    """Poll a small set of DOM assertions through Playwright locators without eval."""
    timeout_s = timeout / 1000.0 if timeout > 500 else float(timeout)
    deadline = time.monotonic() + timeout_s
    expression = expression.strip()

    def matches(source):
        source = source.strip()
        if source.startswith("!") and not source.startswith("!="):
            return not matches(source[1:].strip())
        alternatives = source.split(" || ")
        if len(alternatives) > 1:
            return any(matches(part) for part in alternatives)

        if "window.scan2cadViewer" in source:
            try:
                return bool(page.evaluate("() => Boolean(window.scan2cadViewer && window.scan2cadViewer.displayedCount > 0)"))
            except Exception:
                return False

        selector_match = re.search(r"document\.querySelector(All)?\(['\"]([^'\"]+)['\"]\)", source)
        if not selector_match:
            raise AssertionError(f"Unsupported browser condition: {source}")
        all_matches, selector = selector_match.groups()
        locator = page.locator(selector)

        if "!document.querySelector" in source or "! document.querySelector" in source:
            return locator.count() == 0
        if "===null" in source or "=== null" in source:
            return locator.count() == 0
        if "!==null" in source or "!== null" in source:
            return locator.count() > 0
        if ".style.display" in source and "!==" in source and "'none'" in source:
            return locator.is_visible()
        if ".hidden===false" in source or ".hidden === false" in source:
            return locator.is_visible()
        if ".hidden===true" in source or ".hidden === true" in source:
            return not locator.is_visible()
        if "!!document.querySelector" in source:
            return locator.count() > 0
        if ".naturalWidth" in source:
            expected = int(re.search(r"(?:===|>=|>)\s*(\d+)", source).group(1))
            try:
                return locator.evaluate("el => el.naturalWidth") == expected
            except Exception:
                return False
        if ".width > 0" in source:
            try:
                return locator.evaluate("el => el.width > 0")
            except Exception:
                return False
        if ".alt.includes(" in source:
            expected = re.search(r"\.alt\.includes\(['\"]([^'\"]+)['\"]\)", source).group(1)
            return expected in (locator.get_attribute("alt") or "")
        if ".textContent.includes(" in source:
            expected_match = re.search(r"\.textContent\.includes\(['\"]([^'\"]+)['\"]\)", source)
            expected = expected_match.group(1) if expected_match else arg
            return expected in (locator.text_content() or "")
        if ".textContent.endsWith(" in source:
            expected = re.search(r"\.textContent\.endsWith\(([^)]+)\)", source).group(1).strip("'\" ")
            return (locator.text_content() or "").endswith(expected)
        if ".children.length" in source:
            count = locator.locator("> *").count()
            expected = int(re.search(r"(?:===|>=|>)\s*(\d+)", source).group(1))
            operator = re.search(r"(===|>=|>)\s*\d+", source).group(1)
            if operator == ">=":
                return count >= expected
            if operator == ">":
                return count > expected
            return count == expected
        if ".options.length" in source or all_matches:
            if ".options.length" in source:
                count = locator.locator("option").count()
            else:
                count = locator.count()
            expected = arg if "arguments[0]" in source else int(re.search(r"(?:===|>=|>)\s*(\d+)", source).group(1))
            if "arguments[0]" in source:
                return count > expected
            operator = re.search(r"(===|>=|>)\s*\d+", source).group(1)
            if operator == ">=":
                return count >= expected
            if operator == ">":
                return count > expected
            return count == expected
        raise AssertionError(f"Unsupported browser condition: {source}")

    while True:
        if matches(expression):
            return
        if time.monotonic() >= deadline:
            selector_match = re.search(r"document\.querySelector(?:All)?\(['\"]([^'\"]+)['\"]\)", expression)
            observed = ""
            if selector_match:
                try:
                    observed = page.locator(selector_match.group(1)).inner_text(timeout=1_000)
                except Exception as error:
                    observed = f"<{type(error).__name__}: {error}>"
            raise AssertionError(f"Timed out waiting for browser condition: {expression}; observed={observed[:500]}")
        page.wait_for_timeout(100)

