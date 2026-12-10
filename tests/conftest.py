from __future__ import annotations
from collections.abc import Iterator
from pathlib import Path
from typing import Any
import os, re, time
import pytest, shutil

ROOT=Path(__file__).resolve().parents[1]
PLY=ROOT/'fixtures/synthetic_four_hole_plate.ply'

@pytest.fixture(autouse=True)
def allow_test_input_roots(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    roots=(ROOT/'fixtures',tmp_path)
    monkeypatch.setenv('SCAN2CAD_ALLOWED_FILE_ROOTS',os.pathsep.join(map(str,roots)))


@pytest.fixture
def adaptive_reconstruction_ram(monkeypatch: pytest.MonkeyPatch) -> None:
    # These workflow tests require the backends to run while the host load varies.
    monkeypatch.setattr(
        'scan2cad_recovery.adaptive.backends.registry._available_ram_mb',
        lambda: 2048.0,
    )


def _find_system_chrome() -> str | None:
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


def _find_playwright_chromium() -> str | None:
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


def find_chrome() -> str | None:
    configured = os.environ.get('SCAN2CAD_BROWSER_EXECUTABLE')
    if configured and not Path(configured).is_file():
        raise RuntimeError('CONFIGURED_CHROMIUM_NOT_FOUND')
    browser = configured or _find_playwright_chromium() or _find_system_chrome()
    if browser is None and os.environ.get('SCAN2CAD_REQUIRE_BROWSER_E2E') == '1':
        raise RuntimeError('CHROMIUM_NOT_INSTALLED')
    return browser

def create_project_in_browser(page: Any, name: str = 'Browser E2E project') -> None:
    page.locator('#studio-primary-nav a[href="#projects-overview"]').click()
    page.locator('#projects-overview-name').fill(name)
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator('#editor-panel').wait_for(state='visible')

def open_model_workflow_in_browser(page: Any) -> None:
    if not page.locator('#editor-panel').is_visible():
        create_project_in_browser(page)
    page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
    page.locator('#pipeline-wizard').wait_for(state='visible')

def show_sources_in_browser(page: Any) -> None:
    """Open the source drawer through its visible control, preserving selection."""
    toggle = page.locator('#workspace-sources-toggle')
    if toggle.get_attribute('aria-expanded') != 'true':
        toggle.click()


def prepare_model_in_browser(page: Any) -> None:
    """Explicitly confirm the selected scale, then stop before reconstruction."""
    prepare = page.locator('#wizard-prepare-btn')
    if prepare.is_visible():
        prepare.click()
    page.locator('#wizard-build-intro').wait_for(state='visible')


def build_model_in_browser(page: Any) -> None:
    """Exercise the separate Prepare and Build decisions in the guided flow."""
    prepare_model_in_browser(page)
    page.locator('#wizard-run-btn').click()


def reveal_studio_control(page: Any, selector: str) -> Any:
    """Navigate and disclose an existing control without bypassing readiness.

    Domain regression tests can use this when exercising specialized operations.
    It clicks the real stage buttons and disclosure summaries, and never changes
    hidden/disabled attributes or application state to make an action possible.
    """
    target = page.locator(selector)
    target.wait_for(state='attached')
    location = target.evaluate("""element => ({
        settings: Boolean(element.closest('#settings-view')),
        workspace: Boolean(element.closest('#editor-panel')),
        sources: Boolean(element.closest('#editor-sidebar')),
        stages: element.closest('[data-workflow-stages]')?.dataset.workflowStages || ''
    })""")
    if location['settings'] and not page.locator('#settings-view').is_visible():
        page.locator('#studio-primary-nav a[href="#studio-settings-panel"]').click()
    elif location['workspace']:
        if not page.locator('#editor-panel').is_visible():
            page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
        page.locator('#editor-panel').wait_for(state='visible')
        if location['stages']:
            allowed = location['stages'].split()
            current = page.locator('#editor-workspace').get_attribute('data-workflow-stage')
            if current not in allowed:
                # Prefer the model-building stage for tools also available as a
                # scan-free custom-definition path in Add scans.
                for stage in [value for value in ('3', '4', '2', '1') if value in allowed]:
                    button = page.locator(f'#step-node-{stage}')
                    if not button.is_disabled() and button.get_attribute('aria-disabled') != 'true':
                        button.click()
                        break
                else:
                    raise AssertionError(f'No available workflow stage for {selector}; required: {allowed}')
        if location['sources']:
            show_sources_in_browser(page)
    # XPath returns ancestors in document order: open the outside disclosure first.
    for disclosure in target.locator('xpath=ancestor::details').all():
        if disclosure.get_attribute('open') is None:
            if disclosure.get_attribute('id') == 'advanced-tools-section':
                page.locator('#workspace-stage-tools').click()
            else:
                disclosure.locator(':scope > summary').click()
    return target


def select_saved_project_in_browser(page: Any, project_id: str) -> None:
    selector=page.locator('#wizard-project-select')
    page.locator(f'#wizard-project-select option[value="{project_id}"]').wait_for(state='attached')
    project_name=page.locator(f'#wizard-project-select option[value="{project_id}"]').inner_text()
    page.locator('#projects-overview').wait_for(state='visible')
    page.locator('.projects-overview-card').filter(
        has=page.get_by_role('heading', name=project_name, exact=True)
    ).get_by_role('button').click()
    page.wait_for_function("id => document.querySelector('#project-list').value===id", arg=project_id, timeout=30_000)
    page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
    show_sources_in_browser(page)
    page.locator('#wizard-saved-projects').wait_for(state='visible')
    projects=page.locator('#wizard-saved-projects')
    if projects.get_attribute('open') is None:
        with page.expect_response(lambda response:response.request.method=='GET' and response.url.endswith('/api/v1/projects')):
            projects.locator('summary').click()
    page.locator(f'#wizard-project-select option[value="{project_id}"]').wait_for(state='attached')
    selector.select_option(project_id)
    try:
        page.wait_for_function("id => document.querySelector('#project-list').value===id && document.querySelector('#wizard-saved-status').textContent.trim()", arg=project_id, timeout=30_000)
    except Exception as exc:
        state = page.evaluate("""() => ({
            view: document.body.dataset.studioView,
            project: document.querySelector('#project-list')?.value,
            savedProject: document.querySelector('#wizard-project-select')?.value,
            savedStatus: document.querySelector('#wizard-saved-status')?.textContent,
            projectOptions: [...(document.querySelector('#project-list')?.options ?? [])].map(option => option.value),
            savedOptions: [...(document.querySelector('#wizard-project-select')?.options ?? [])].map(option => option.value),
        })""")
        raise AssertionError(f'saved project selection did not settle: {state!r}') from exc

def open_existing_project_in_browser(page: Any, project_id: str) -> None:
    page.locator('#studio-language').select_option('cs')
    page.locator('#studio-primary-nav a[href="#projects-overview"]').click()
    select_saved_project_in_browser(page, project_id)
    scans = page.locator('#wizard-scan-select option')
    if scans.count() > 1:
        page.locator('#wizard-scan-select').select_option(index=1)
        page.locator('#wizard-open-scan').click()
        page.locator('#wizard-step-2').wait_for(state='visible')
    else:
        return
    advanced = page.locator('#advanced-tools-section')
    if advanced.get_attribute('open') is None:
        page.locator('#workspace-stage-tools').click()
    page.locator('#scan-cleaning-panel > summary').wait_for(state='visible')


def select_saved_scan_in_browser(page: Any, asset_id: str) -> None:
    page.locator('#step-node-1').click()
    page.locator('#wizard-scan-select').select_option(asset_id)
    page.locator('#wizard-open-scan').click()
    page.locator('#wizard-step-2').wait_for(state='visible')


def upload_files_in_browser(page: Any, files: Any) -> None:
    with page.expect_file_chooser() as chooser:
        page.locator('#wizard-dropzone').click()
    chooser.value.set_files(files)


def wait_for_photo_annotation_image(page: Any) -> None:
    """A canvas element exists before its asynchronous reference image is drawn."""
    page.wait_for_function("""() => {
        const canvas = document.querySelector('#photo-annotation-canvas');
        return canvas && canvas.getContext('2d').getImageData(0, 0, 1, 1).data[3] === 255;
    }""")

@pytest.fixture
def fixture_client(tmp_path: Path) -> Iterator[tuple[Any, Path]]:
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app

    app=create_app(tmp_path/'workspace',token='T'*48)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'T'*48}) as c:
        yield c,tmp_path/'workspace'


def project_and_import(client: Any) -> tuple[str, str]:
    p=client.post('/api/v1/projects',json={'name':'Synthetic benchmark'});assert p.status_code==201,p.text
    project_id=p.json()['id']
    upload=client.post(f'/api/v1/projects/{project_id}/upload?expected_revision=0&filename=fixture.ply',
                       content=PLY.read_bytes(),headers={'Content-Type':'application/octet-stream'})
    assert upload.status_code==201,upload.text
    return project_id,upload.json()['asset_id']


def wait_for_browser_condition(
    page: Any, expression: str, *, arg: Any = None, timeout: int = 30_000
) -> None:
    """Poll a small set of DOM assertions through Playwright locators without eval."""
    timeout_s = timeout / 1000.0 if timeout > 500 else float(timeout)
    deadline = time.monotonic() + timeout_s
    expression = expression.strip()

    def matches(source: str) -> bool:
        source = source.strip()

        def capture(pattern: str, group: int = 1) -> str:
            match = re.search(pattern, source)
            if match is None:
                raise AssertionError(f"Unsupported browser condition: {source}")
            value = match.group(group)
            if value is None:
                raise AssertionError(f"Missing capture in browser condition: {source}")
            return value

        alternatives = source.split(" || ")
        if len(alternatives) > 1:
            return any(matches(part) for part in alternatives)

        if source.startswith("!!") or (source.startswith("!") and not source.startswith("!=")):
            negated = source.startswith("!") and not source.startswith("!!")
            query = source[2:].strip() if source.startswith("!!") else source[1:].strip()
            selector_match = re.fullmatch(
                r"document\.querySelector(?:All)?\(['\"]([^'\"]+)['\"]\)", query
            )
            if selector_match is not None:
                exists = page.locator(selector_match.group(1)).count() > 0
                return not exists if negated else exists
            return not matches(query) if negated else matches(query)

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
            return bool(locator.count() == 0)
        if "===null" in source or "=== null" in source:
            return bool(locator.count() == 0)
        if "!==null" in source or "!== null" in source:
            return bool(locator.count() > 0)
        if ".style.display" in source and "!==" in source and "'none'" in source:
            return bool(locator.is_visible())
        if ".hidden===false" in source or ".hidden === false" in source:
            return bool(locator.is_visible())
        if ".hidden===true" in source or ".hidden === true" in source:
            return not bool(locator.is_visible())
        if "!!document.querySelector" in source:
            return bool(locator.count() > 0)
        if ".naturalWidth" in source:
            expected_width = int(capture(r"(?:===|>=|>)\s*(\d+)", group=1))
            operator = capture(r"(===|>=|>)\s*\d+")
            try:
                actual_width = locator.evaluate("el => el.naturalWidth")
                if operator == ">=":
                    return bool(actual_width >= expected_width)
                if operator == ">":
                    return bool(actual_width > expected_width)
                return bool(actual_width == expected_width)
            except Exception:
                return False
        if ".width > 0" in source:
            try:
                return bool(locator.evaluate("el => el.width > 0"))
            except Exception:
                return False
        if ".alt.includes(" in source:
            expected = capture(r"\.alt\.includes\(['\"]([^'\"]+)['\"]\)")
            return bool(expected in (locator.get_attribute("alt") or ""))
        if ".textContent.includes(" in source:
            expected_match = re.search(r"\.textContent\.includes\(['\"]([^'\"]+)['\"]\)", source)
            expected_text = expected_match.group(1) if expected_match else arg
            if not isinstance(expected_text, str):
                raise AssertionError(f"Missing text in browser condition: {source}")
            return bool(expected_text in (locator.text_content() or ""))
        if ".textContent.endsWith(" in source:
            expected_suffix = capture(r"\.textContent\.endsWith\(([^)]+)\)").strip("'\" ")
            return bool((locator.text_content() or "").endswith(expected_suffix))
        if ".children.length" in source:
            count = locator.locator("> *").count()
            expected_children = int(capture(r"(?:===|>=|>)\s*(\d+)", group=1))
            operator = capture(r"(===|>=|>)\s*\d+")
            if operator == ">=":
                return bool(count >= expected_children)
            if operator == ">":
                return bool(count > expected_children)
            return bool(count == expected_children)
        if ".options.length" in source or all_matches:
            if ".options.length" in source:
                count = locator.locator("option").count()
            else:
                count = locator.count()
            if "arguments[0]" in source:
                if not isinstance(arg, int):
                    raise AssertionError(f"Expected integer argument in browser condition: {source}")
                return bool(count > arg)
            expected_options = int(capture(r"(?:===|>=|>)\s*(\d+)", group=1))
            operator = capture(r"(===|>=|>)\s*\d+")
            if operator == ">=":
                return bool(count >= expected_options)
            if operator == ">":
                return bool(count > expected_options)
            return bool(count == expected_options)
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
