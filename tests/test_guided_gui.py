"""Test the integrated Guided Scan-to-CAD Pipeline GUI elements."""
from pathlib import Path
from html.parser import HTMLParser
import pytest
pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent


class ElementsById(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.elements = {}
        self.feed(source)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if "id" in attrs:
            self.elements[attrs["id"]] = (tag, attrs)

def test_guided_pipeline_html_and_js_elements():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.ts").read_text(encoding="utf-8")
    err_js = (ROOT / "web" / "app" / "error-copy.mts").read_text(encoding="utf-8")
    messages = (ROOT / "web" / "app" / "locales" / "messages.ts").read_text(encoding="utf-8")
    elements = ElementsById(html).elements

    # 1. Check Wizard Stepper & Dropzone
    assert 'id="pipeline-wizard"' in html
    tag, dropzone = elements["wizard-dropzone"]
    assert tag == "button" and dropzone["type"] == "button"
    assert dropzone["aria-describedby"] == "wizard-upload-hint"
    assert '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,' in html
    assert 'id="wizard-file-input"' in html
    assert 'id="wizard-upload-progress"' in html

    # 2. Check Step 2 Inspection & Scale
    assert 'id="wizard-step-2"' in html
    assert 'scale-preset-btn' in html
    assert 'Which units does your scan use?' in html
    assert 'id="wizard-scale-input"' in html
    assert 'id="wizard-custom-scale-toggle"' in html
    assert 'id="wizard-custom-scale-reference"' in html
    assert 'id="wizard-design-intent"' in html
    assert 'More options: refine the proposal' in html
    assert 'id="wizard-scale-confirm"' not in html
    assert 'id="wizard-run-btn"' in html
    assert 'id="wizard-prepare-btn"' in html
    assert '· SHA:' not in js
    assert "document.createElement('button')" in js

    # Avoid developer-facing labels in the main scan flow.
    assert 'měřených bodů & CAD modelu [D]' not in html
    assert 'WebGL2' not in html
    assert 'Caliper' not in html
    assert 'Lokální session token' not in html

    # 3. Check Step 3 saved reconstruction progress and recovery controls
    assert 'id="wizard-step-3"' in html
    assert elements['wizard-reconstruction-progress'][1]['max'] == '7'
    assert 'id="wizard-reconstruction-skeleton"' in html
    assert 'id="reconstruction-step-primitives_segmented"' in html
    assert 'id="wizard-reconstruction-resume"' in html
    assert 'id="wizard-reconstruction-cancel"' in html
    assert 'id="wizard-reconstruction-retry"' in html
    assert 'Server zatím neposkytuje živý průběh výpočtu' not in html

    # 4. Check Step 4 Deliverables & Downloads
    assert 'id="wizard-step-4"' in html
    assert 'id="wizard-metrology-summary"' in html
    assert 'id="wizard-downloads-grid"' in html
    workflow = (ROOT / "web" / "app" / "workflow.mts").read_text(encoding="utf-8")
    workflow_ui = (ROOT / "web" / "app" / "workflow-ui.mts").read_text(encoding="utf-8")
    download_options = (ROOT / "web" / "app" / "wizard-download-options.mts").read_text(encoding="utf-8")
    assert 'deps.bindAttribute(card, "aria-label", item.title)' in download_options
    assert 'metrology["calibrated"] === true && metrology["certified"] === true' in err_js
    assert 'error.copy.metrologyStatusLabel.approximate.estimate.no.verified.measurement.report' in err_js
    assert "Orientační odhad · bez ověřeného měřicího protokolu" in messages
    assert "Třída shody" not in html
    assert 'id="wizard-new-scan-btn"' in html

    # 5. Check existing application interactions
    assert 'createWorkflowStepNavigator' in workflow_ui
    assert 'createStudioStageSynchronizer' in js
    assert 'localStepChanged(step)' in js
    assert 'renderWizardDownloads' in js
    assert 'bundle.zip' in download_options
