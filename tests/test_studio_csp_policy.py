import json
import re
from html.parser import HTMLParser
from pathlib import Path

from scan2cad_recovery.studio_security import STUDIO_CSP
import pytest
pytestmark = pytest.mark.unit


ROOT = Path(__file__).resolve().parents[1]
MIGRATED_WIZARD_CLASSES = {
    "pipeline-wizard",
    "pipeline-heading-row",
    "wizard-title",
    "wizard-description",
    "wizard-badge",
    "wizard-dropzone-icon",
    "wizard-dropzone-label",
    "wizard-upload-hint",
    "wizard-saved-projects",
    "wizard-saved-list",
    "wizard-file-input",
    "wizard-upload-progress",
    "wizard-upload-progress-row",
    "wizard-upload-progress-track",
    "wizard-upload-progress-bar",
    "wizard-multiscan-review",
    "wizard-multiscan-review-title",
    "wizard-multiscan-adjust-summary",
    "wizard-stat-row",
    "wizard-stat-name",
    "wizard-stat-details",
    "wizard-change-file",
    "wizard-section-spaced",
    "wizard-section-description",
    "wizard-photo-input",
    "wizard-reference-photos",
    "wizard-scale-confirm-label",
    "wizard-scale-confirm-checkbox",
    "wizard-scale-confirm-help",
    "wizard-scale-entry",
    "wizard-scale-question",
    "wizard-scale-presets",
    "wizard-scale-preset",
    "wizard-custom-scale-label",
    "wizard-custom-scale-measure-label",
    "wizard-custom-scale-input",
    "wizard-custom-scale-reference",
    "wizard-details-panel",
    "wizard-details-label",
    "wizard-design-checkbox",
    "wizard-design-title",
    "wizard-design-help",
    "wizard-ai-intent-label",
    "wizard-ai-intent-input",
    "wizard-run-row",
    "wizard-run-note",
    "wizard-step-3",
    "wizard-step-3-header",
    "wizard-step-3-title",
    "wizard-step-3-copy",
    "wizard-success-banner",
    "wizard-success-icon",
    "wizard-success-title",
    "wizard-success-desc",
    "wizard-metrology-summary",
    "wizard-metric-card",
    "wizard-metric-label",
    "wizard-metric-status",
    "wizard-metric-rms",
    "wizard-metric-value",
    "wizard-copilot-panel",
    "wizard-copilot-summary",
    "wizard-copilot-heading-row",
    "wizard-copilot-heading-icon",
    "wizard-copilot-heading",
    "wizard-copilot-description",
    "wizard-copilot-badge",
    "wizard-copilot-chat-history",
    "wizard-copilot-initial-message",
    "wizard-copilot-quick-actions",
    "wizard-copilot-input-row",
    "wizard-copilot-input",
    "wizard-copilot-send",
    "wizard-download-heading",
    "wizard-new-scan-row",
    "wizard-new-scan-btn",
    "wizard-inspect-cad-btn",
    "viewer-viewport-layout",
    "scan-viewport-wrap",
    "scan-viewport",
    "scan-overlay",
    "scan-protected-regions",
    "scan-unknown-regions",
    "scan-axis-overlay",
    "scan-axis-drag-handle",
    "reference-compare-panel",
    "reference-compare-choices",
    "reference-compare-image",
    "photo-annotation-panel",
    "photo-annotation-help",
    "photo-annotation-select",
    "photo-annotation-actions",
    "photo-annotation-list",
    "ai-assistant-grid",
    "studio-select",
    "studio-select-spaced",
    "studio-select-compact",
    "studio-select-analysis",
    "studio-textarea",
    "registration-grid",
    "params-grid",
    "smart-gpu-build",
    "design-around-grid",
    "da-report",
    "constraint-grid",
    "clean-cut-grid",
    "clean-axis-cross-view",
    "clean-axis-line-view",
    "clean-sector-review",
    "clean-axis-input-grid",
    "clean-plane-input-grid",
    "clean-exclusion-grid",
    "compiler-ir-json",
    "terminal-toolbar",
    "terminal-status",
    "terminal-frame",
    "terminal-screen",
    "terminal-input-row",
    "terminal-input",
    "terminal-send-btn",
    "viewer-layer-options",
    "viewer-layer-summary",
    "viewer-layer-fieldset",
    "viewer-layer-note",
    "advanced-tools-section",
    "advanced-tools-summary",
    "advanced-tools-grid",
    "candidate-history-section",
}


class _ClassStyles(HTMLParser):
    def __init__(self):
        super().__init__()
        self.classes = {}
        self.attributes = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.attributes.append({"tag": tag, **attrs})
        for name in attrs.get("class", "").split():
            self.classes.setdefault(name, []).append(attrs)


def _directives(policy):
    return {
        parts[0]: parts[1:]
        for directive in policy.split(";")
        if (parts := directive.strip().split())
    }


def test_studio_css_is_external_and_inline_style_elements_are_blocked():
    html_files = list((ROOT / "web").rglob("*.html"))
    index_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    styles = ROOT / "web" / "studio.css"

    assert (ROOT / "web" / "index.html") in html_files
    for path in html_files:
        html = path.read_text(encoding="utf-8")
        assert "<style" not in html.lower(), path.name
        assert re.search(r"<script\b(?![^>]*\bsrc\s*=)[^>]*>\s*\S", html, re.IGNORECASE) is None, path.name
        assert re.search(r"\son[a-z0-9_-]+\s*=", html, re.IGNORECASE) is None, path.name
    assert '<link rel="stylesheet" href="/studio/studio.css">' in index_html
    assert '<link rel="stylesheet" href="/studio/csp-migration.css">' in index_html
    assert styles.is_file() and styles.stat().st_size > 0
    assert (ROOT / "web" / "csp-migration.css").is_file()

    directives = _directives(STUDIO_CSP)
    assert directives["script-src"] == ["'self'"]
    assert directives["style-src"] == ["'self'"]
    assert directives["style-src-elem"] == ["'self'"]
    assert "style-src-attr" not in directives


def test_tauri_csp_matches_studio_style_restrictions():
    config = json.loads((ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    directives = _directives(config["tauri"]["security"]["csp"])

    assert directives["script-src"] == ["'self'"]
    assert directives["style-src"] == ["'self'"]
    assert directives["style-src-elem"] == ["'self'"]
    assert "style-src-attr" not in directives


def test_primary_wizard_style_attributes_are_externalized():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "web" / "studio.css").read_text(encoding="utf-8")
    parser = _ClassStyles()
    parser.feed(html)

    inline_style_elements = [f"{attrs.get('id') or attrs.get('class') or attrs['tag']}: {attrs['style']}" for attrs in parser.attributes if "style" in attrs]
    assert not inline_style_elements, f"inline style attributes remain: {inline_style_elements}"

    # A redesigned shell can retire presentation classes. The security contract
    # applies to the controls that still exist, not to a historical layout.
    for class_name in MIGRATED_WIZARD_CLASSES & parser.classes.keys():
        assert f".{class_name}" in css
        assert all("style" not in attrs for attrs in parser.classes[class_name])


def test_viewer_overlay_updates_do_not_write_inline_styles():
    viewer = (ROOT / "web" / "viewer.ts").read_text(encoding="utf-8")
    overlays = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "web").glob("viewer-*-overlay.ts"))
    unknown_regions = (ROOT / "web" / "viewer-unknown-regions.ts").read_text(encoding="utf-8")

    assert ".style.display" not in viewer + overlays
    assert ".style.stroke" not in viewer + overlays
    assert "classList.add('is-visible')" in overlays
    assert "classList.remove('is-visible')" in overlays
    assert "line.setAttribute('stroke', '#38bdf8')" in unknown_regions


def test_studio_scripts_do_not_write_inline_styles():
    scripts = list((ROOT / "web").glob("*.js"))
    write_pattern = re.compile(r"\.style(?:\.[A-Za-z_$][\w$]*)?\s*=|\.style\.setProperty\s*\(")
    offenders = [path.name for path in scripts if write_pattern.search(path.read_text(encoding="utf-8"))]
    html_sink_pattern = re.compile(r"\.(?:innerHTML|outerHTML)\s*=|\.insertAdjacentHTML\s*\(|document\.write\s*\(|createContextualFragment\s*\(")
    html_sink_offenders = [path.name for path in scripts if html_sink_pattern.search(path.read_text(encoding="utf-8"))]
    tauri_startup = (ROOT / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")

    assert not offenders, f"inline CSSOM style writes remain: {offenders}"
    assert not html_sink_offenders, f"dynamic HTML sinks remain: {html_sink_offenders}"
    assert (ROOT / "web" / "certificate.css").is_file()
    assert ".style.cssText" not in tauri_startup
