from __future__ import annotations

import os
from pathlib import Path
import subprocess
import time
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from conftest import PLY
from test_guided_studio_browser import guided_page

if TYPE_CHECKING:
    from playwright.sync_api import Page

pytestmark = pytest.mark.browser


def test_pcvr_stage_update_hydrates_open_desktop_workspace(guided_page: Any) -> None:
    page, client, errors = guided_page
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-name").fill("Shared desktop and PCVR stage")
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator("#editor-panel").wait_for(state="visible")
    project_id = page.evaluate("window.state.project.id")
    assert page.locator("#editor-workspace").get_attribute("data-workflow-stage") == "1"

    response = client.post(
        f"/api/v1/projects/{project_id}/studio/stage",
        json={"stage": "cad", "stage_index": 2, "source": "pcvr"},
        headers={"Origin": str(client.base_url).rstrip("/")},
    )
    assert response.status_code == 200, response.text

    page.locator('#editor-workspace[data-workflow-stage="3"]').wait_for(timeout=8_000)
    assert not errors


def test_desktop_open_preserves_saved_pcvr_stage_until_user_changes_it(guided_page: Any) -> None:
    page, client, errors = guided_page
    origin = {"Origin": str(client.base_url).rstrip("/")}
    project = client.post("/api/v1/projects", json={"name": "PCVR stage before desktop opens"}, headers=origin)
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    stage_path = f"/api/v1/projects/{project_id}/studio/stage"
    response = client.post(stage_path, json={"stage": "cad", "stage_index": 2, "source": "pcvr"}, headers=origin)
    assert response.status_code == 200, response.text

    page.reload(wait_until="domcontentloaded")
    page.locator(f'.projects-overview-card[data-project-id="{project_id}"]').get_by_role("button").click()
    page.locator('#editor-workspace[data-workflow-stage="3"]').wait_for(timeout=8_000)
    assert client.get(stage_path).json()["source"] == "pcvr"

    with page.expect_response(lambda item: item.url.endswith(stage_path) and item.request.method == "POST") as posted:
        page.locator("#step-node-1").click()
    assert posted.value.ok
    saved = client.get(stage_path).json()
    assert (saved["stage"], saved["stage_index"], saved["source"]) == ("scan", 0, "desktop")
    assert not errors



def test_desktop_reads_pcvr_stage_after_its_own_stage_write_is_rejected(guided_page: Any) -> None:
    page, client, errors = guided_page
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-name").fill("Rejected desktop stage")
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator('#editor-workspace[data-workflow-stage="1"]').wait_for()
    project_id = page.evaluate("window.state.project.id")
    stage_path = f"/api/v1/projects/{project_id}/studio/stage"
    origin = {"Origin": str(client.base_url).rstrip("/")}
    assert client.post(
        stage_path,
        json={"stage": "cad", "stage_index": 2, "source": "pcvr"},
        headers=origin,
    ).is_success
    page.locator('#editor-workspace[data-workflow-stage="3"]').wait_for()

    denied = []

    def reject_desktop_post(route: Any) -> None:
        if route.request.method != "POST":
            route.continue_()
            return
        denied.append(route.request.post_data_json)
        route.fulfill(status=409, json={"detail": {"code": "PROJECT_REVISION_CONFLICT"}})

    page.route(f"**{stage_path}", reject_desktop_post)
    page.locator("#step-node-1").click()
    page.locator('#editor-workspace[data-workflow-stage="1"]').wait_for()
    page.locator('#editor-workspace[data-workflow-stage="3"]').wait_for(timeout=8_000)

    assert denied == [{"stage": "scan", "stage_index": 0, "source": "desktop"}]
    assert not errors


@pytest.mark.skipif(
    "SCAN2CAD_TEST_UNITY_PROJECT" not in os.environ,
    reason="set SCAN2CAD_TEST_UNITY_PROJECT to an isolated Unity project for the real round trip",
)
def test_desktop_and_unity_hud_round_trip(
    guided_page: tuple[Page, httpx.Client, list[str]], tmp_path: Path
) -> None:
    page, client, errors = guided_page
    editor = Path(os.environ["SCAN2CAD_UNITY_EDITOR"]).resolve(strict=True)
    unity_project = Path(os.environ["SCAN2CAD_TEST_UNITY_PROJECT"]).resolve(strict=True)
    assert (unity_project / "Assets/Scenes/Scan2CADQuestPCVR.unity").is_file()
    token = client.cookies.get("scan2cad_session")
    assert token and len(token) >= 32
    address = str(client.base_url).rstrip("/")
    origin = {"Origin": address}

    project = client.post("/api/v1/projects", json={"name": "Studio and Unity workflow"}, headers=origin)
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    base = f"/api/v1/projects/{project_id}"
    upload = client.post(
        base + "/upload?expected_revision=0&filename=source.ply",
        content=PLY.read_bytes(),
        headers={**origin, "Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    asset = upload.json()
    stage_path = base + "/studio/stage"
    initial = client.post(stage_path, json={"stage": "clean", "stage_index": 1, "source": "pcvr"}, headers=origin)
    assert initial.is_success, initial.text
    page.reload(wait_until="domcontentloaded")
    page.locator(f'.projects-overview-card[data-project-id="{project_id}"]').get_by_role("button").click()
    page.locator('#editor-workspace[data-workflow-stage="2"]').wait_for()

    log = tmp_path / "unity-stage-sync.log"
    command = [
        str(editor), "-batchmode", "-nographics", "-projectPath", str(unity_project),
        "-executeMethod", "Scan2CAD.EditorTools.QuestStageSyncChecks.RunDesktopRoundTrip",
        "-logFile", str(log),
    ]
    unity_env = {
        **os.environ,
        "SCAN2CAD_PCVR_SERVER": address,
        "SCAN2CAD_SESSION_TOKEN": token,
        "SCAN2CAD_PCVR_PROJECT": project_id,
        "SCAN2CAD_PCVR_ASSET": asset["asset_id"],
        "SCAN2CAD_PCVR_REVISION": str(asset["revision"]),
    }
    unity_env.pop("SCAN2CAD_PCVR_CANDIDATE", None)
    process = subprocess.Popen(
        command, env=unity_env, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        until = time.monotonic() + 180
        while not log.is_file() or "PCVR observed the initial Prepare stage" not in log.read_text(
            encoding="utf-8", errors="replace"
        ):
            assert process.poll() is None, f"Unity exited during startup. See {log}"
            assert time.monotonic() < until, f"Unity did not observe the initial Prepare stage. See {log}"
            page.wait_for_timeout(250)

        with page.expect_response(
            lambda result: result.url.endswith(stage_path) and result.request.method == "POST"
        ) as posted:
            page.locator("#step-node-1").click()
            page.locator('#editor-workspace[data-workflow-stage="1"]').wait_for()
        assert posted.value.ok and posted.value.json()["source"] == "desktop"

        page.locator('#editor-workspace[data-workflow-stage="2"]').wait_for(timeout=20_000)
        assert process.wait(timeout=30) == 0, f"Unity did not write the Prepare stage. See {log}"
        assert "PCVR HUD stage write verified" in log.read_text(encoding="utf-8", errors="replace")
        saved = client.get(stage_path).json()
        assert (saved["stage"], saved["stage_index"], saved["source"]) == ("clean", 1, "pcvr")
        assert not errors
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
