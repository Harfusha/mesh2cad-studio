import re

from scan2cad_recovery.metrology import generate_html_certificate
import pytest
pytestmark = pytest.mark.unit


def test_generated_metrology_report_uses_external_csp_compatible_styles() -> None:
    html = generate_html_certificate(
        part_id="<script>alert(1)</script>",
        family="PLATE",
        evaluation={
            "status": "CONFORMING",
            "achieved_class_name": "Fine",
            "max_absolute_deviation_mm": 0.1,
            "mean_absolute_deviation_mm": 0.05,
            "features": {
                "length": {
                    "deviation_mm": 0.1,
                    "tolerances": {"f": 0.05, "m": 0.1},
                    "passes": {"m": True},
                    "nominal_mm": 10.0,
                    "measured_mm": 10.1,
                }
            },
        },
    )

    assert "<style" not in html.lower()
    assert re.search(r"\sstyle\s*=", html, re.IGNORECASE) is None
    assert '<link rel="stylesheet" href="/studio/certificate.css">' in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
