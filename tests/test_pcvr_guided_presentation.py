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


def test_catalog_has_equal_interpolation_arguments_in_both_languages():
    for key, (english, czech) in catalog().items():
        assert english.strip() and czech.strip(), key
        placeholders = lambda value: re.findall(r'\{(\d+)(?::[^}]+)?\}', value)
        assert sorted(placeholders(english)) == sorted(placeholders(czech)), key


def test_all_explicit_ui_translation_references_exist():
    messages = catalog()
    for path in SOURCES.glob('*.cs'):
        source = path.read_text(encoding="utf-8")
        keys = re.findall(r'QuestUiText\.T\(\s*"(\w+)"', source)
        if path.name == 'QuestCaptureHud.cs':
            keys += re.findall(r'(?:Action|UnitButton)\([^,]+,\s*"(\w+)"', source)
        if path.name == 'QuestHeatmapViewer.cs':
            keys += re.findall(r'Set(?:Status|Probe)\(\s*"(\w+)"', source)
        assert set(keys) <= messages.keys(), (path.name, set(keys) - messages.keys())


def test_scene_keeps_service_references_and_removes_serialized_button_wall():
    scene = (ROOT / 'pcvr/Assets/Scenes/Scan2CADQuestPCVR.unity').read_text(encoding="utf-8")
    blocks = re.split(r'^--- !u!', scene, flags=re.MULTILINE)[1:]
    ids = {int(re.match(r'\d+ &(\d+)', block)[1]) for block in blocks}
    hud_guid = re.search(r'^guid: (\w+)', (SOURCES / 'QuestCaptureHud.cs.meta').read_text(), re.MULTILINE)[1]
    hud = next(block for block in blocks if 'guid: ' + hud_guid in block)
    for field in ('realtime', 'workspace', 'capture', 'sourceOverlay', 'orchestrator', 'hudPointer'):
        target = int(re.search(r'^  ' + field + r': \{fileID: (\d+)\}', hud, re.MULTILINE)[1])
        assert target in ids, field
    assert 'm_Name: Cockpit panel\n' not in scene
    assert 'm_Name: Compact passthrough HUD\n' not in scene
    for block in blocks:
        children = re.search(r'^  m_Children:\n((?:  - \{fileID: \d+\}\n)*)', block, re.MULTILINE)
        for child in re.findall(r'fileID: (\d+)', children[1] if children else ""):
            assert int(child) in ids, f"Dangling scene child {child}"


def test_new_scripts_have_unique_unity_metadata():
    guids = {}
    for meta in SOURCES.rglob('*.cs.meta'):
        match = re.search(r'^guid: ([0-9a-f]{32})$', meta.read_text(), re.MULTILINE)
        assert match, meta
        guid = match[1]
        assert guid not in guids, (meta, guids.get(guid))
        guids[guid] = meta
    for name in ('QuestGuidedWorkflow', 'QuestUiText'):
        assert (SOURCES / f'{name}.cs.meta').is_file()


def test_ui_pointer_cancels_without_firing_when_focus_or_target_is_lost():
    source = (SOURCES / 'QuestVrHudPointer.cs').read_text()
    assert 'ReleasePress(false)' in source
    assert 'allowClick && pressed == release && pressed.activeInHierarchy' in source
    assert 'OnApplicationFocus(bool focused)' in source
    assert 'FindHit(secondaryCanvas' in source
    for name in ('QuestPointBrush', 'QuestDirectModeler', 'QuestVirtualCaliper', 'QuestRadiusGauge'):
        source = (SOURCES / f'{name}.cs').read_text()
        assert 'uiPointer.IsPointingAtUI' in source, name


def test_units_are_explicit_and_bound_to_the_current_source_revision():
    hud = (SOURCES / 'QuestCaptureHud.cs').read_text()
    assert 'private float selectedUnitScale;' in hud
    assert 'unitProjectId == capture.ProjectId' in hud
    assert 'unitAssetId == workspace.SelectedSourceId' in hud
    assert 'unitRevision == capture.CurrentRevision' in hud
    assert 'capture.TriggerInitialCalibration(unitAssetId, unitRevision, selectedUnitScale' in hud
    assert 'if (!UnitSelectionCurrent)' in hud
