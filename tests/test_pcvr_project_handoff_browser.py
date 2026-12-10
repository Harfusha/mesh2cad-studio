"""PCVR-to-desktop project handoff against the authenticated local Studio."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
from typing import TYPE_CHECKING
from urllib.parse import urlencode, urlsplit, urlunsplit

import httpx
import pytest
import trimesh

from conftest import PLY, create_project_in_browser
from test_guided_studio_browser import guided_page

if TYPE_CHECKING:
    from playwright.sync_api import Page

pytestmark = pytest.mark.browser


def test_studio_handoff_query_reopens_the_same_project(guided_page: tuple[Page, httpx.Client, list[str]]) -> None:
    page, _client, errors = guided_page
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-name").fill("PCVR handoff")
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator("#editor-panel").wait_for(state="visible")
    project_id = page.evaluate("window.state.project.id")

    parts = urlsplit(page.url)
    handoff_url = urlunsplit((parts.scheme, parts.netloc, "/studio/", urlencode({"project_id": project_id}), ""))
    page.goto(handoff_url, wait_until="domcontentloaded")
    page.wait_for_function(
        "id => window.state.project?.id === id && document.querySelector('#project-list')?.value === id",
        arg=project_id,
    )
    page.locator("#editor-panel").wait_for(state="visible")

    assert page.locator("#project-list").input_value() == project_id
    assert not errors


@pytest.mark.parametrize("same_project", [True, False], ids=["selected-scan", "other-project"])
def test_studio_handoff_restores_only_the_projects_selected_scan(guided_page: tuple[Page, httpx.Client, list[str]], same_project: bool) -> None:
    page, client, errors = guided_page
    origin = {"Origin": str(client.base_url).rstrip("/")}

    def create_project(name: str) -> str:
        response = client.post("/api/v1/projects", json={"name": name}, headers=origin)
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    project_id = create_project("PCVR scan handoff")
    upload_project = project_id if same_project else create_project("Separate PCVR project")
    upload = client.post(
        f"/api/v1/projects/{upload_project}/upload?expected_revision=0&filename=vr-selected.ply",
        content=PLY.read_bytes(),
        headers={**origin, "Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    asset_id = upload.json()["asset_id"]
    path = f"/api/v1/projects/{project_id}/studio/stage"
    assert client.post(
        path, json={"stage": "scan", "stage_index": 0, "source": "pcvr"}, headers=origin
    ).is_success

    query = urlencode({"project_id": project_id, "asset_id": asset_id})
    page.goto(f"{origin['Origin']}/studio/?{query}", wait_until="domcontentloaded")
    page.locator("#editor-panel").wait_for(state="visible")

    if same_project:
        page.locator(f'#editor-panel[data-pcvr-asset-id="{asset_id}"]').wait_for()
        page.locator("#workflow-feedback").filter(has_text="Scan and reference data loaded.").wait_for()
        assert page.locator("#asset-list").input_value() == asset_id
    else:
        page.locator("#workflow-feedback").filter(has_text="The scan was not found.").wait_for()
        assert page.locator("#editor-panel").get_attribute("data-pcvr-asset-id") is None

    assert page.locator("#editor-workspace").get_attribute("data-workflow-stage") == "1"
    saved = client.get(path).json()
    assert (saved["stage"], saved["source"]) == ("scan", "pcvr")
    assert not errors


def test_studio_handoff_restores_only_the_projects_selected_cad_model(
    guided_page: tuple[Page, httpx.Client, list[str]], tmp_path: Path
) -> None:
    page, client, errors = guided_page
    address = str(client.base_url).rstrip("/")
    origin = {"Origin": address}

    source = tmp_path / "surface-scan.ply"
    surface = trimesh.creation.icosphere(subdivisions=2)
    surface.update_faces(surface.triangles_center[:, 2] < 0.5)
    surface.remove_unreferenced_vertices()
    surface.export(source)
    create_project_in_browser(page, "PCVR model handoff")
    page.locator("#wizard-file-input").set_input_files(str(source))
    page.locator("#wizard-step-2").wait_for(state="visible")
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    page.locator("#wizard-run-btn").click()
    page.locator('#wizard-step-4:not([hidden]), #workflow-feedback[data-kind="error"]').first.wait_for(
        state="visible", timeout=90_000
    )
    assert page.locator("#wizard-step-4").is_visible(), page.locator("#workflow-feedback").text_content()
    assert page.locator("#wizard-success-title").inner_text().startswith("Open surface")
    project_id = page.evaluate("window.state.project.id")
    candidate_id = page.evaluate("window.state.candidate.candidate_id")
    stage = f"/api/v1/projects/{project_id}/studio/stage"
    assert client.post(
        stage, json={"stage": "clean", "stage_index": 1, "source": "pcvr"}, headers=origin
    ).is_success

    page.add_init_script("""(() => {
        window.__TAURI__ = { tauri: { invoke: async (command, args) => {
            if (command === 'launch_pcvr') window.__pcvrLaunch = args;
            return { installed: true, running: false };
        } } };
    })();""")
    query = urlencode({"project_id": project_id, "candidate_id": candidate_id})
    page.goto(f"{address}/studio/?{query}", wait_until="domcontentloaded")
    page.locator('#editor-workspace[data-workflow-stage="2"]').wait_for()
    page.wait_for_function(
        "id => window.state.candidate?.candidate_id === id && !document.querySelector('#viewer-mode-model').disabled",
        arg=candidate_id, timeout=30_000,
    )
    assert page.locator("#wizard-model-select").input_value() == candidate_id
    assert page.locator("#editor-workspace").get_attribute("data-workflow-stage") == "2"
    assert page.locator("#candidate-confirm").is_hidden()
    saved = client.get(stage).json()
    assert (saved["stage"], saved["source"]) == ("clean", "pcvr")

    page.locator('#studio-primary-nav a[data-view="settings"]').click()
    page.locator("#pcvr-launch").click()
    args = page.evaluate("window.__pcvrLaunch")
    assert args == {
        "projectId": project_id, "candidateId": candidate_id,
        "revision": client.get(f"/api/v1/projects/{project_id}").json()["revision"],
    }
    if "SCAN2CAD_TEST_UNITY_PROJECT" in os.environ:
        token = client.cookies.get("scan2cad_session")
        assert token
        environment = dict(
            os.environ, SCAN2CAD_PCVR_SERVER=address, SCAN2CAD_SESSION_TOKEN=token,
            SCAN2CAD_PCVR_PROJECT=args["projectId"], SCAN2CAD_PCVR_CANDIDATE=args["candidateId"],
            SCAN2CAD_PCVR_REVISION=str(args["revision"]),
        )
        environment.pop("SCAN2CAD_PCVR_ASSET", None)
        unity_log = tmp_path / "unity-model-handoff.log"
        process = subprocess.run(
            [
                os.environ["SCAN2CAD_UNITY_EDITOR"], "-batchmode", "-nographics",
                "-projectPath", os.environ["SCAN2CAD_TEST_UNITY_PROJECT"],
                "-executeMethod", "Scan2CAD.EditorTools.QuestStageSyncChecks.RunDesktopModelHandoff",
                "-logFile", str(unity_log),
            ],
            env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=180,
        )
        assert process.returncode == 0, f"Unity model launch failed. See {unity_log}"
        assert "PCVR restored the desktop CAD model and preview" in unity_log.read_text(encoding="utf-8", errors="replace")

    other = client.post("/api/v1/projects", json={"name": "Separate CAD project"}, headers=origin)
    assert other.status_code == 201, other.text
    query = urlencode({"project_id": other.json()["id"], "candidate_id": candidate_id})
    page.goto(f"{address}/studio/?{query}", wait_until="domcontentloaded")
    page.locator("#editor-panel").wait_for(state="visible")
    page.locator("#workflow-feedback").filter(has_text="The model could not be loaded or verified.").wait_for()
    assert not page.locator("#wizard-model-select").input_value()
    assert page.evaluate("window.state.candidate") is None
    assert not errors
