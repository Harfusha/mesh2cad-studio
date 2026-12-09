"""Localization and scene integration checks; Unity/headset checks are separate."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "pcvr/Assets/Scan2CAD"


def catalog() -> dict[str, tuple[str, str]]:
    source = (SOURCES / "QuestUiText.cs").read_text(encoding="utf-8")
    string = r'"(?:[^"\\]|\\.)*"'
    records = re.findall(r'\{\s*"(\w+)",\s*new\[\]\s*\{\s*(' + string + r'),\s*(' + string + r')\s*\}\s*\}', source)
    assert len(records) >= 80
    assert len({key for key, _, _ in records}) == len(records), "Duplicate localization key"
    return {key: (json.loads(en), json.loads(cs)) for key, en, cs in records}


def _match(pattern: str, source: str, flags: int = 0) -> re.Match[str]:
    match = re.search(pattern, source, flags)
    assert match is not None, pattern
    return match


def _placeholders(value: str) -> list[str]:
    return re.findall(r'\{(\d+)(?::[^}]+)?\}', value)


def test_catalog_has_equal_interpolation_arguments_in_both_languages() -> None:
    for key, (english, czech) in catalog().items():
        assert english.strip() and czech.strip(), key
        assert sorted(_placeholders(english)) == sorted(_placeholders(czech)), key


def test_all_explicit_ui_translation_references_exist() -> None:
    messages = catalog()
    for path in SOURCES.glob('*.cs'):
        source = path.read_text(encoding="utf-8")
        keys = re.findall(r'QuestUiText\.T\(\s*"(\w+)"', source)
        if path.name == 'QuestCaptureHud.cs':
            keys += re.findall(r'Action\([^,]+,\s*"(\w+)"', source)
            keys += re.findall(r'UnitButton\(\s*"(\w+)"', source)
        if path.name == 'QuestHeatmapViewer.cs':
            keys += re.findall(r'Set(?:Status|Probe)\(\s*"(\w+)"', source)
        assert set(keys) <= messages.keys(), (path.name, set(keys) - messages.keys())


def test_compact_hud_surfaces_pairing_and_capture_status() -> None:
    hud = (SOURCES / "QuestCaptureHud.cs").read_text(encoding="utf-8")
    compact = hud.split("private string CompactInstruction()", 1)[1].split("private string CompactIdentity()", 1)[0]
    assert compact.index('QuestUiText.T("pair_first")') < compact.index('QuestUiText.T("project_first")')
    assert 'Label(compactPanel.transform, TaskHeading' in hud
    assert "compactStatus.text = captureStatus ??" in hud
    assert 'status.text = compactStatus.text = QuestUiText.T("export_saved")' in hud


def test_scene_keeps_service_references_and_removes_serialized_button_wall() -> None:
    scene = (ROOT / 'pcvr/Assets/Scenes/Scan2CADQuestPCVR.unity').read_text(encoding="utf-8")
    blocks = re.split(r'^--- !u!', scene, flags=re.MULTILINE)[1:]
    ids = {int(_match(r'\d+ &(\d+)', block)[1]) for block in blocks}
    hud_guid = _match(r'^guid: (\w+)', (SOURCES / 'QuestCaptureHud.cs.meta').read_text(), re.MULTILINE)[1]
    hud = next(block for block in blocks if 'guid: ' + hud_guid in block)
    for field in ('realtime', 'workspace', 'capture', 'sourceOverlay', 'orchestrator', 'hudPointer'):
        target = int(_match(r'^  ' + field + r': \{fileID: (\d+)\}', hud, re.MULTILINE)[1])
        assert target in ids, field
    assert 'm_Name: Cockpit panel\n' not in scene
    assert 'm_Name: Compact passthrough HUD\n' not in scene
    for block in blocks:
        children = re.search(r'^  m_Children:\n((?:  - \{fileID: \d+\}\n)*)', block, re.MULTILINE)
        for child in re.findall(r'fileID: (\d+)', children[1] if children else ""):
            assert int(child) in ids, f"Dangling scene child {child}"


def test_new_scripts_have_unique_unity_metadata() -> None:
    guids: dict[str, Path] = {}
    for meta in SOURCES.rglob('*.cs.meta'):
        match = re.search(r'^guid: ([0-9a-f]{32})$', meta.read_text(), re.MULTILINE)
        assert match, meta
        assert match is not None
        guid = match[1]
        assert guid not in guids, (meta, guids.get(guid))
        guids[guid] = meta
    for name in ('QuestGuidedWorkflow', 'QuestUiText', 'QuestHudText', 'QuestWorkspaceState'):
        assert (SOURCES / f'{name}.cs.meta').is_file()


def test_ui_pointer_cancels_without_firing_when_focus_or_target_is_lost() -> None:
    source = (SOURCES / 'QuestVrHudPointer.cs').read_text()
    assert 'ReleasePress(false)' in source
    assert 'allowClick && pressed == release && pressed.activeInHierarchy' in source
    assert 'OnApplicationFocus(bool focused)' in source
    assert 'waitForTriggerRelease = true;' in source
    assert '!wasPressed && !waitForTriggerRelease' in source
    assert 'FindHit(secondaryCanvas' in source
    for name in ('QuestPointBrush', 'QuestDirectModeler', 'QuestVirtualCaliper', 'QuestRadiusGauge'):
        source = (SOURCES / f'{name}.cs').read_text()
        assert 'uiPointer.IsPointingAtUI' in source, name


def test_units_are_explicit_and_bound_to_the_current_source_revision() -> None:
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text()
    assert 'private float selectedUnitScale;' in hud
    assert 'unitProjectId == capture.ProjectId' in hud
    assert 'unitAssetId == workspace.SelectedSourceId' in hud
    assert 'unitRevision == capture.CurrentRevision' in hud
    assert 'capture.TriggerInitialCalibration(unitAssetId, unitRevision, selectedUnitScale' in hud
    assert 'if (!UnitSelectionCurrent)' in hud


def test_review_text_has_bounded_pages_and_explicit_actions() -> None:
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text()
    assert 'reviewPages.AddRange(QuestHudText.Pages(text))' in hud
    assert 'reviewText.text = reviewPages.Count == 0 ? "" : reviewPages[reviewPage]' in hud
    assert 'RequiresReview && !ReviewFullyShown' in hud
    assert 'highestReviewPage = Math.Max(highestReviewPage, reviewPage)' in hud
    assert 'if (text.Length > 0) surface = Surface.Task;' in hud
    assert 'workspace.ObservationReviewPending' in hud
    assert 'CancelObservationReview' in hud


def test_review_confirmation_requires_the_visible_review_panel() -> None:
    hud = (SOURCES / "QuestCaptureHud.cs").read_text(encoding="utf-8")
    action = hud.split("public void PrimaryAction()", 1)[1].split("private void RefreshPresentation()", 1)[0]
    assert action.index("RequiresReview && !ReviewVisible") < action.index("RequiresReview && !ReviewFullyShown")
    assert "private bool ReviewVisible => reviewPanel != null && reviewPanel.activeInHierarchy" in hud
    assert "highestReviewPage = -1" in hud
    assert "reviewPanel.activeInHierarchy && reviewPages.Count > 0" in hud


def test_headset_workspace_modes_keep_task_review_and_tools_on_separate_surfaces() -> None:
    hud = (SOURCES / "QuestCaptureHud.cs").read_text(encoding="utf-8")
    assert "enum Surface { Task, Tools, Navigation, Details }" in hud
    assert "taskPanel.SetActive(surface == Surface.Task && !showReview)" in hud
    assert "reviewPanel.SetActive(showReview)" in hud
    assert "toolsPanel.SetActive(surface == Surface.Tools && !RequiresReview)" in hud
    assert "navigationPanel.SetActive(surface == Surface.Navigation && !RequiresReview)" in hud
    assert "detailsPanel.SetActive(surface == Surface.Details)" in hud
    assert "if (RequiresReview) OpenWorkspace(); else PrimaryAction();" in hud


def test_observation_review_cannot_transfer_to_a_different_project_revision_or_capture() -> None:
    workspace = (SOURCES / 'QuestVrWorkspace.cs').read_text()
    assert 'catalog.project_id + "|" + catalog.revision + "|" + SelectedObservation.workflow_id + "|" + SelectedObservation.sha256' in workspace
    assert 'acceptArmedContext == ObservationReviewContext' in workspace
    assert 'if (!ObservationReviewPending)' in workspace
    assert 'ObservationReviewPending || (bridge != null' in workspace
    assert 'public bool risk_acknowledged = true;' in workspace
    assert 'public bool user_confirmed = true;' in workspace


def test_controller_shortcuts_respect_ui_focus_and_distance_probe_ownership() -> None:
    workspace = (SOURCES / 'QuestVrWorkspace.cs').read_text()
    undo = (SOURCES / 'QuestUndoManager.cs').read_text()
    assert '!pointingAtUi && controllerModeSwitchEnabled' in workspace
    assert 'string? blocked = ModeChangeBlockedReason;' in workspace
    assert 'workspace.Readiness.ReviewPending' in undo
    assert 'uiPointer.IsPointingAtUI' in undo
    assert 'comparison.enabled' in undo
    wrist = (SOURCES / 'QuestWristMenu.cs').read_text()
    assert 'undoManager.CanUseHistory && undoManager.CanUndo' in wrist


def test_project_picker_owns_controller_input_and_has_four_project_slots() -> None:
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text(encoding='utf-8')
    wrist = (SOURCES / 'QuestWristMenu.cs').read_text(encoding='utf-8')
    update = hud.split('private void Update()', 1)[1].split('private void ControllerAdvance()', 1)[0]
    assert 'ProjectPageSize = 4' in hud
    assert 'else if (ProjectPickerVisible) UpdateProjectPickerInput();' in update
    assert update.index('UpdateProjectPickerInput();') < update.index('ControllerAdvance();')
    assert 'inspectionModeLastFrame && CanOpenProjects' in update
    assert 'projectStickEngaged' in update and 'stick.sqrMagnitude' in update
    assert 'workspace.OpenProjectAt(index)' in hud and 'workspace.CreateProject()' in hud
    assert 'workspace.ActiveProjectIndex' in hud and 'workspace.ProjectStatusAt(index)' in hud
    open_project = hud.split('private void OpenProject(int index)', 1)[1].split('private void CreateProjectFromPicker()', 1)[0]
    assert open_project.index('displayedProjectIds[index % ProjectPageSize] != workspace.ProjectIdAt(index)') < open_project.index('workspace.OpenProjectAt(index)')
    assert 'ProjectPickerVisible || Measuring' in hud
    assert 'hud.OpenProjects()' in wrist


def test_project_stage_is_restored_and_background_reconstruction_keeps_picker_available() -> None:
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text(encoding='utf-8')
    restore = hud.split('private void RestoreTaskStage()', 1)[1].split('private void RefreshPresentation()', 1)[0]
    assert 'projectStages.TryGetValue(lastProject' in restore
    assert 'workspace.OpensAtCompletedCandidate' in restore
    assert 'orchestrator.StageBlockedReason(' in restore
    assert 'projectStages[lastProject] = Stage' in hud
    primary = hud.split('private bool PrimaryEnabled()', 1)[1].split('public void PrimaryAction()', 1)[0]
    assert 'if (ReconstructionInProgress) return false;' in primary
    assert 'workspace.SelectedReconstructionLabel' in hud
    can_open = hud.split('public bool CanOpenProjects =>', 1)[1].split(';', 1)[0]
    assert 'IsInspectionMode' in can_open and 'Busy' not in can_open


def test_job_controls_use_selected_job_state_and_show_confirmation() -> None:
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text()
    workspace = (SOURCES / 'QuestVrWorkspace.cs').read_text()
    assert 'workspace.SelectedJobLabel' in hud
    for action in ('pause', 'resume', 'cancel'):
        assert f'workspace.CanControlSelectedJob("{action}")' in hud
    assert 'IsJobCancellationArmed ? "confirm_cancel_job" : "workflow_cancel"' in hud
    assert 'if (!CanControlSelectedJob(action)) return;' in workspace
    change_workflow = workspace.split('private void ChangeWorkflow(', 1)[1].split(
        '[Serializable] private sealed class SupplementResult', 1
    )[0]
    assert re.search(
        r'WorkflowActionPath\(\s*bridge\.ProjectId,\s*selected\.workflow_id,\s*'
        r'selected\.type,\s*action,\s*selected\.adaptive\)',
        change_workflow,
    )


def test_active_tools_are_named_and_can_stop_without_changing_stage() -> None:
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text()
    assert 'private void StopActiveTool()' in hud
    assert 'if (Measuring || Editing) { StopActiveTool(); return; }' in hud
    assert 'directModeler?.CancelEdit()' in hud
    assert 'returnToModelAfterTool && !Busy && !RequiresReview && !CapturePending' in hud
    assert 'CompactIdentity()' in hud
    assert 'workspace.ModelPositionLabel' in hud


def test_quiet_catalog_refresh_defers_activity_and_does_not_set_foreground_busy() -> None:
    workspace = (SOURCES / 'QuestVrWorkspace.cs').read_text()
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text()
    assert 'QuestWorkspaceRefresh.IsBlocking(busy, loadingProjects, runningCatalog, foregroundCatalog, catalogRefreshQueued)' in workspace
    assert 'StartCoroutine(FetchCatalog(false, false))' in workspace
    assert 'localInteractionActive()' in workspace
    assert 'viewport.IsManipulating' in workspace
    assert 'workspace.BindInteractionState(() => ProjectPickerVisible || Measuring || Editing || JigActive' in hud
    fetch = workspace[workspace.index('private IEnumerator FetchCatalog'):workspace.index('private string SelectedIdentifier')]
    assert fetch.index('(!foreground && (!CanPollCatalog || catalogRefreshQueued))') > fetch.index('yield return request.SendWebRequest()')
    assert 'QuestWorkspaceRefresh.CanAcceptCatalog' in fetch
    assert 'if (!foregroundCatalog) catalogRequest?.Abort();' in fetch


def test_every_catalog_selection_change_reconciles_visible_geometry() -> None:
    workspace = (SOURCES / 'QuestVrWorkspace.cs').read_text()
    fetch = workspace[workspace.index('private IEnumerator FetchCatalog'):workspace.index('private string SelectedIdentifier')]
    assert fetch.index('string previouslySelected = SelectedIdentifier();') > fetch.index('yield return request.SendWebRequest()')
    assert 'QuestWorkspaceRefresh.ResolveSelection(identifiers,' in fetch
    assert fetch.index('ClearSelectedPreview();') < fetch.index('catalog = parsed;')
    assert 'loadModel || selectionChanged || !PreviewMatchesSelection || previewState.Phase == QuestPreviewPhase.Empty' in fetch
    assert 'yield return LoadSelectedModel();' in fetch
    assert 'ModelSelectionChanging?.Invoke(preferredSelected);' in fetch
    assert 'ModelSelectionChanging?.Invoke(PreviewMatchesSelection);' in fetch
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text()
    assert 'if (!preserveHistory && orchestrator != null)' in hud
    assert 'ModelSelectionChanging?.Invoke(false);' in workspace


def test_failed_previews_offer_retry_and_late_results_cannot_cross_selection() -> None:
    workspace = (SOURCES / 'QuestVrWorkspace.cs').read_text()
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text()
    load = workspace[workspace.index('private IEnumerator LoadSelectedModel'):workspace.index('public void OpenFullStudioOnDesktop')]
    assert load.index('currentPreviewId = "";') < load.index('yield return request.SendWebRequest()')
    assert load.index('previewState.IsCurrent(previewGeneration, bridge.ProjectId, SelectedIdentifier(), SelectedPreviewUnits)') < load.index('viewport.Display(')
    assert 'preview.units == expectedUnits' in load
    assert 'previewState.Complete' in load
    assert 'if (PreviewNeedsRecovery) { workspace.RetrySelectedPreview(); return; }' in hud
    assert 'QuestUiText.T("retry_preview")' in hud
    assert 'guide.text = compactGuide.text = QuestUiText.T("preview_retry_hint")' in hud
    assert 'if (!Busy && HasCandidate && workspace.HasSelectedPreview)' in hud


def test_delayed_stage_failure_is_bound_to_the_original_project() -> None:
    source = (SOURCES / 'QuestStudioOrchestrator.cs').read_text()
    assert 'string requestedProject = captureBridge.ProjectId;' in source
    assert 'QuestWorkspaceRefresh.IsCurrentStageRequest(requestedProject, captureBridge.ProjectId, generation, stageSyncGeneration)' in source
