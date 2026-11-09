"""Automated ISO 2768-1 / ISO 286 Metrology Tolerance Classifier and Certificate Generator.

Evaluates dimensional deviations of reconstructed CAD models against ground truth or CMM
measurements, determines ISO 2768 tolerance compliance class (Fine / Medium / Coarse / Very Coarse),
and generates clean standalone HTML metrology inspection certificates.
"""
from __future__ import annotations
import math
from typing import Any

# ISO 2768-1 Linear dimension tolerance classes (in mm)
# Table: (min_dim, max_dim): {class: tolerance_mm}
ISO_2768_LINEAR_TOLERANCES = [
    ((0.5, 3.0),   {"f": 0.05, "m": 0.10, "c": 0.20, "v": 0.50}),
    ((3.0, 6.0),   {"f": 0.05, "m": 0.10, "c": 0.30, "v": 0.50}),
    ((6.0, 30.0),  {"f": 0.10, "m": 0.20, "c": 0.50, "v": 1.00}),
    ((30.0, 120.0), {"f": 0.15, "m": 0.30, "c": 0.80, "v": 1.50}),
    ((120.0, 400.0),{"f": 0.20, "m": 0.50, "c": 1.20, "v": 2.50}),
    ((400.0, 1000.0),{"f": 0.30, "m": 0.80, "c": 2.00, "v": 4.00}),
]

CLASS_NAMES = {
    "f": "ISO 2768-f (Fine / Precision)",
    "m": "ISO 2768-m (Medium / Standard Machining)",
    "c": "ISO 2768-c (Coarse)",
    "v": "ISO 2768-v (Very Coarse)",
}


def _extract_float(val: Any) -> float | None:
    """Safely extract float from raw float, str, or metadata dict ({'value': ...})."""
    if val is None:
        return None
    if isinstance(val, dict):
        if "value" in val:
            return _extract_float(val["value"])
        if "nominal" in val:
            return _extract_float(val["nominal"])
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def get_iso_tolerance(nominal_dim_mm: float, tolerance_class: str = "m") -> float:
    """Return permissible dimensional deviation (+/- mm) for a given nominal size under ISO 2768-1."""
    d = abs(float(nominal_dim_mm))
    for (low, high), tols in ISO_2768_LINEAR_TOLERANCES:
        if low <= d <= high:
            return tols.get(tolerance_class, tols["m"])
    if d < 0.5:
        return 0.05
    return 3.00


def evaluate_iso_compliance(
    nominal_parameters: dict[str, Any],
    measured_parameters: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate dimensional deviations against ISO 2768-1 classes and determine highest matching class."""
    details = {}
    max_err = 0.0
    sum_err = 0.0
    count = 0

    evaluated_classes = ["f", "m", "c", "v"]
    class_passes = {cls: True for cls in evaluated_classes}

    for key, raw_nom in sorted(nominal_parameters.items()):
        if key not in measured_parameters:
            continue
        nom_val = _extract_float(raw_nom)
        meas_val = _extract_float(measured_parameters[key])
        if nom_val is None or meas_val is None:
            continue
        diff = abs(meas_val - nom_val)
        max_err = max(max_err, diff)
        sum_err += diff
        count += 1

        feature_eval = {
            "nominal_mm": round(nom_val, 4),
            "measured_mm": round(meas_val, 4),
            "deviation_mm": round(diff, 4),
            "tolerances": {},
            "passes": {},
        }

        for cls in evaluated_classes:
            tol = get_iso_tolerance(nom_val, cls)
            passes = diff <= tol
            feature_eval["tolerances"][cls] = tol
            feature_eval["passes"][cls] = passes
            if not passes:
                class_passes[cls] = False

        details[key] = feature_eval

    # Highest achieved class
    achieved_class = "FAILED"
    for cls in ["f", "m", "c", "v"]:
        if class_passes.get(cls, False):
            achieved_class = cls
            break

    mean_err = round(sum_err / max(1, count), 4)

    return {
        "status": "CONFORMING" if achieved_class != "FAILED" else "NON_CONFORMING",
        "achieved_class": achieved_class,
        "achieved_class_name": CLASS_NAMES.get(achieved_class, "Out of ISO 2768 tolerance"),
        "features_evaluated_count": count,
        "max_absolute_deviation_mm": round(max_err, 4),
        "mean_absolute_deviation_mm": mean_err,
        "features": details,
    }


def generate_html_certificate(
    part_id: str,
    family: str,
    evaluation: dict[str, Any],
    instrument: str | None = None,
    certificate_id: str | None = None,
) -> str:
    """Generate a computed dimensional comparison report; never imply physical certification."""
    from html import escape

    cert_id = escape(certificate_id or f"S2C-REVIEW-{part_id[:12].upper()}")
    part_label = escape(str(part_id))
    family_label = escape(str(family))
    instrument_label = escape(instrument) if instrument else "Not recorded"
    status = evaluation.get("status", "UNKNOWN")
    achieved = escape(str(evaluation.get("achieved_class_name", "N/A")))
    max_dev = evaluation.get("max_absolute_deviation_mm", 0.0)
    mean_dev = evaluation.get("mean_absolute_deviation_mm", 0.0)
    features = evaluation.get("features", {})

    status_color = "#10b981" if status == "CONFORMING" else "#ef4444"
    status_badge = f'<span style="background:{status_color};color:#fff;padding:4px 12px;border-radius:12px;font-weight:bold;">{escape(str(status))}</span>'

    rows = []
    for k, v in features.items():
        dev = v["deviation_mm"]
        f_tol = v["tolerances"].get("f", 0.05)
        m_tol = v["tolerances"].get("m", 0.10)
        passes_m = v["passes"].get("m", False)
        pass_badge = "PASS" if passes_m else "EXCEEDED"
        p_color = "#10b981" if passes_m else "#ef4444"

        rows.append(f"""
        <tr>
          <td style="padding:8px;border-bottom:1px solid #e2e8f0;font-weight:600;">{escape(str(k))}</td>
          <td style="padding:8px;border-bottom:1px solid #e2e8f0;text-align:right;">{v['nominal_mm']:.3f} mm</td>
          <td style="padding:8px;border-bottom:1px solid #e2e8f0;text-align:right;">{v['measured_mm']:.3f} mm</td>
          <td style="padding:8px;border-bottom:1px solid #e2e8f0;text-align:right;font-weight:600;">{dev:.4f} mm</td>
          <td style="padding:8px;border-bottom:1px solid #e2e8f0;text-align:right;color:#64748b;">±{m_tol:.3f} mm</td>
          <td style="padding:8px;border-bottom:1px solid #e2e8f0;text-align:center;"><span style="color:{p_color};font-weight:bold;">{pass_badge}</span></td>
        </tr>
        """)

    table_body = "\n".join(rows)

    return f"""<!DOCTYPE html>
<html lang="cs">
<head>
<meta charset="utf-8">
<title>Scan2CAD · Kontrola rozměrů - {cert_id}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #1e293b; margin: 0; padding: 24px; }}
  .cert-container {{ max-width: 850px; margin: 0 auto; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); padding: 32px; }}
  .header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #0f172a; padding-bottom: 16px; margin-bottom: 24px; }}
  .title {{ font-size: 24px; font-weight: 800; color: #0f172a; }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin-bottom: 24px; background: #f1f5f9; padding: 16px; border-radius: 6px; }}
  .meta-item {{ font-size: 14px; }}
  .meta-label {{ color: #64748b; font-weight: 600; margin-right: 6px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 14px; }}
  th {{ background: #f8fafc; color: #475569; text-align: left; padding: 10px 8px; border-bottom: 2px solid #cbd5e1; font-weight: 700; }}
  .footer {{ margin-top: 32px; border-top: 1px solid #e2e8f0; padding-top: 16px; font-size: 12px; color: #94a3b8; text-align: center; }}
</style>
</head>
<body>
<div class="cert-container">
  <div class="header">
    <div>
      <div class="title">KONTROLA ROZMĚRŮ</div>
      <div style="font-size:13px;color:#64748b;">Výpočtové porovnání · tolerance dle ISO 2768-1</div>
    </div>
    <div>{status_badge}</div>
  </div>

  <div class="meta-grid">
    <div class="meta-item"><span class="meta-label">ID přehledu:</span>{cert_id}</div>
    <div class="meta-item"><span class="meta-label">Tolerance:</span>ISO 2768-1</div>
    <div class="meta-item"><span class="meta-label">Projekt / soubor:</span>{part_label}</div>
    <div class="meta-item"><span class="meta-label">Typ CAD:</span>{family_label}</div>
    <div class="meta-item"><span class="meta-label">Přístroj:</span>{instrument_label}</div>
    <div class="meta-item"><span class="meta-label">Vypočtená třída tolerance:</span><strong>{achieved}</strong></div>
    <div class="meta-item"><span class="meta-label">Největší odchylka:</span><strong>{max_dev:.4f} mm</strong></div>
    <div class="meta-item"><span class="meta-label">Průměrná odchylka:</span><strong>{mean_dev:.4f} mm</strong></div>
  </div>

  <h3 style="margin-top:24px;margin-bottom:8px;font-size:16px;">Porovnání rozměrů</h3>
  <table>
    <thead>
      <tr>
        <th>Rozměr</th>
        <th style="text-align:right;">Nominální</th>
        <th style="text-align:right;">Porovnávaná hodnota</th>
        <th style="text-align:right;">Odchylka</th>
        <th style="text-align:right;">Tolerance (ISO-m)</th>
        <th style="text-align:center;">Výsledek</th>
      </tr>
    </thead>
    <tbody>
      {table_body}
    </tbody>
  </table>

  <div class="footer">
    Jde o výpočtové porovnání skenu a CAD modelu, nikoli o fyzické měření nebo ISO certifikát.
  </div>
</div>
</body>
</html>"""
