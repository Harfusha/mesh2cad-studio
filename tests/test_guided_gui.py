"""Test the integrated Guided Scan-to-CAD Pipeline GUI elements."""
from pathlib import Path
import pytest
pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent

def test_guided_pipeline_html_and_js_elements():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    err_js = (ROOT / "web" / "error-copy.js").read_text(encoding="utf-8")

    # 1. Check Wizard Stepper & Dropzone
    assert 'id="pipeline-wizard"' in html
    assert '<button type="button" class="wizard-dropzone" id="wizard-dropzone" aria-describedby="wizard-upload-hint">' in html
    assert '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,' in html
    assert 'id="wizard-file-input"' in html
    assert 'id="wizard-upload-progress"' in html

    # 2. Check Step 2 Inspection & Scale
    assert 'id="wizard-step-2"' in html
    assert 'scale-preset-btn' in html
    assert 'Jaké jednotky jsou použité ve skenu?' in html
    assert 'id="wizard-scale-input"' in html
    assert 'id="wizard-custom-scale-toggle"' in html
    assert 'id="wizard-custom-scale-reference"' in html
    assert 'id="wizard-design-intent"' in html
    assert '<summary>Pokročilé: upřesnit návrh</summary>' in html
    assert 'id="wizard-scale-confirm"' not in html
    assert 'id="wizard-run-btn"' in html
    assert '· SHA:' not in js
    assert "document.createElement('button')" in js
    assert "card.setAttribute('aria-label', it.title)" in js

    # Avoid developer-facing labels in the main scan flow.
    assert 'měřených bodů & CAD modelu [D]' not in html
    assert 'WebGL2' not in html
    assert 'Caliper' not in html
    assert 'Lokální session token' not in html

    # 3. Check Step 3 Live Execution Checklist
    assert 'id="wizard-step-3"' in html
    assert 'id="chk-pc"' in html
    assert 'id="chk-ransac"' in html
    assert 'Server zatím neposkytuje živý průběh výpočtu' in html

    # 4. Check Step 4 Deliverables & Downloads
    assert 'id="wizard-step-4"' in html
    assert 'id="wizard-metrology-summary"' in html
    assert 'id="wizard-downloads-grid"' in html
    assert "m.calibrated === true && m.certified === true" in js
    assert "Orientační odhad · bez ověřeného měřicího protokolu" in err_js
    assert "Třída shody" not in html
    assert 'id="wizard-new-scan-btn"' in html

    # 5. Check JS interactions
    assert 'function setWizardStep(n)' in js
    assert 'async function uploadScanFile(file)' in js
    assert 'async function downloadFileFromUrl' in js
    assert 'renderWizardDownloads' in js
    assert 'bundle.zip' in js
