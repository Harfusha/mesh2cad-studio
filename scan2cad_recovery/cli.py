"""Explicit offline vertical slice: calibrated scan -> measured proposal -> native STEP.

The command is deliberately noninteractive and requires TWO explicit review
acknowledgments. It never guesses a scale or silently approves hole topology.
"""

from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
from .geometry import plate_proposal, GeometryError
from .sleeve_geometry import sleeve_proposal
from .bracket_geometry import bracket_proposal
from .spline_fitting import fit_spline_profile, SplineFittingError
from .shaft_geometry import shaft_proposal, ShaftGeometryError
from .importers import file_sha256, load_scan, ScanError, sampling_provenance, write_binary_ply
from .worker_environment import sanitized_worker_environment


def main(argv: list[str] | None = None) -> int:
    from .release_manifest import get_release_manifest

    manifest = get_release_manifest()
    parser = argparse.ArgumentParser(prog="scan2cad-recovery reconstruct")
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {manifest['product_version']} (engine {manifest['engine_version']}, channel {manifest['channel']}, status {manifest['product_status']})",
    )
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--scale-mm-per-source-unit", type=float, default=1.0)
    parser.add_argument("--reference-id", type=str, default="direct-cad-ir")
    parser.add_argument(
        "--family",
        choices=[
            "AUTO",
            "PLATE_FOUR_HOLES",
            "COAXIAL_THROUGH_BORE_SLEEVE",
            "ANGLE_BRACKET_L",
            "ORGANIC_SPLINE_PROFILE",
            "STEPPED_ROTARY_SHAFT",
            "CIRCULAR_FLANGE_BOLT_CIRCLE",
            "SWEPT_PIPE_ELBOW",
            "GENERAL_ARBITRARY",
        ],
        default="GENERAL_ARBITRARY",
    )
    parser.add_argument(
        "--binary-ply",
        action="store_true",
        help="Also export points to binary little-endian PLY format",
    )
    parser.add_argument(
        "--dxf",
        action="store_true",
        help="Export 2D manufacturing DXF drawing (model.dxf)",
    )
    parser.add_argument(
        "--report-html",
        action="store_true",
        help="Export ISO 2768 metrology inspection certificate",
    )
    parser.add_argument(
        "--smart-gpu",
        action="store_true",
        help="Use GPU-accelerated RANSAC, design intent, and CMM metrology",
    )
    parser.add_argument(
        "--adaptive",
        action="store_true",
        help="Run unified closed-loop adaptive hybrid reconstruction workflow",
    )
    parser.add_argument("--confirm-scale", action="store_true")
    parser.add_argument("--confirm-cad", action="store_true")
    args = parser.parse_args(argv)
    stage: Path | None = None
    if args.input.suffix.lower() not in (".ply", ".obj", ".stl", ".json"):
        parser.error("Only PLY, OBJ, STL, and CAD IR JSON are supported")
    if not args.input.is_file() or args.input.is_symlink():
        parser.error("Invalid or symlinked input file")
    if args.output.exists() or args.output.is_symlink():
        parser.error("Output directory must not exist")
    import math

    if not args.confirm_cad:
        parser.error("Explicit --confirm-cad is required")
    if args.input.suffix.lower() != ".json" and not args.confirm_scale:
        parser.error("Explicit --confirm-scale is required for mesh/point-cloud inputs")
    if (
        not math.isfinite(args.scale_mm_per_source_unit)
        or not 0 < args.scale_mm_per_source_unit <= 1e6
    ):
        parser.error("Invalid scale")
    if not 3 <= len(args.reference_id.strip()) <= 160:
        parser.error("Invalid reference ID")
    if args.adaptive:
        from .adaptive.workflow_service import start_adaptive_workflow
        from .store import Store, ident, utc

        args.output.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(
            tempfile.mkdtemp(prefix=".scan2cad-cli-adaptive-", dir=args.output.parent)
        )
        try:
            cli_store = Store(stage / "store")
            pid = ident("project")
            aid = ident("asset")
            kind = args.input.suffix[1:].lower()
            rel = f"raw/{aid}.{kind}"
            with cli_store.transaction() as c:
                c.execute(
                    "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
                    (pid, args.input.stem, 1, utc()),
                )
                dig = cli_store.publish(pid, rel, args.input)
                c.execute(
                    "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                    (aid, pid, kind, rel, dig, args.input.name, utc()),
                )
                c.execute(
                    "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                    (
                        aid,
                        pid,
                        args.scale_mm_per_source_unit,
                        args.reference_id,
                        utc(),
                        json.dumps({
                            "status": "USER_CONFIRMED",
                            "method": "USER_DIRECT_SCALE",
                            "source_coordinate_unit": "unknown",
                            "calibration_uncertainty_mm": None,
                            "uncertainty": {"status": "UNKNOWN"},
                        }),
                    ),
                )
            wf_res = start_adaptive_workflow(
                cli_store,
                pid,
                {"adaptive": True, "asset_id": aid, "profile": "BALANCED"},
                workflow_type="ADAPTIVE_RECONSTRUCTION",
                run_async=False,
            )
            out_stage = stage / "output"
            out_stage.mkdir(parents=True, exist_ok=True)
            cid = wf_res.get("candidate_id")
            if cid:
                with cli_store.connect() as c:
                    arts = c.execute(
                        "SELECT kind,relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=?",
                        (pid, cid),
                    ).fetchall()
                    for a in arts:
                        (out_stage / a["kind"]).write_bytes(
                            cli_store.read_checked(pid, a["relative_path"], a["sha256"])
                        )
            shutil.rmtree(stage / "store", ignore_errors=True)
            os.replace(out_stage, args.output)
            shutil.rmtree(stage, ignore_errors=True)
            stage = None
            step_file = args.output / "model.step"
            step_sha = (
                hashlib.sha256(step_file.read_bytes()).hexdigest()
                if step_file.is_file()
                else None
            )
            print(
                json.dumps(
                    {
                        "status": wf_res.get("status"),
                        "workflow_id": wf_res.get("workflow_id") or wf_res.get("id"),
                        "candidate_id": cid,
                        "step_sha256": step_sha,
                        "quality_metrics": wf_res.get("quality_metrics", {}),
                    }
                )
            )
            return 0
        finally:
            if stage is not None and stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
    if args.input.suffix.lower() == ".json":
        # Direct CAD IR compilation pipeline (§24)
        stage = Path(
            tempfile.mkdtemp(prefix=".scan2cad-cli-ir-", dir=args.output.parent)
        )
        try:
            if getattr(sys, "frozen", False):
                from .cad_worker import main as cad_worker_main

                ret = cad_worker_main(
                    ["--ir", str(args.input), "--output", str(stage / "cad")]
                )
                if ret != 0:
                    return 2
            else:
                env = sanitized_worker_environment()
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "scan2cad_recovery.cad_worker",
                        "--ir",
                        str(args.input),
                        "--output",
                        str(stage / "cad"),
                    ],
                    cwd=Path(__file__).resolve().parent.parent,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=75,
                )
                if result.returncode != 0:
                    print(result.stdout[-1000:], file=sys.stderr)
                    return 2
            for name in (
                "model.cad.json",
                "model.py",
                "model.step",
                "model.stl",
                "validation.json",
            ):
                os.replace(stage / "cad" / name, stage / name)
            shutil.rmtree(stage / "cad")
            os.replace(stage, args.output)
            stage = None
            print(
                json.dumps(
                    {
                        "status": "INSUFFICIENT_DATA",
                        "output": str(args.output),
                        "step_sha256": hashlib.sha256(
                            (args.output / "model.step").read_bytes()
                        ).hexdigest(),
                    }
                )
            )
            return 0
        finally:
            if stage is not None and stage.exists():
                shutil.rmtree(stage)
    if args.smart_gpu:
        from .smart_cad_engine import SmartGPUEngine

        args.output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".scan2cad-cli-smart-", dir=args.output.parent) as temp:
            stage = Path(temp)
            res = SmartGPUEngine().process_and_reconstruct(
                args.input, stage, scale_mm=args.scale_mm_per_source_unit
            )
            if res.get("status") == "REVIEW_REQUIRED":
                refusal = {
                    "status": "REFUSED",
                    "code": res.get("reason_code") or "REVIEW_REQUIRED",
                    "question": res.get("question"),
                    "maximum_faces": res.get("maximum_faces"),
                }
                if res.get("validation_reason"):
                    refusal["validation_reason"] = res["validation_reason"]
                print(json.dumps(refusal), file=sys.stderr)
                return 2
            receipt = json.dumps({
                "status": res["status"],
                "output": str(args.output),
                "step_sha256": file_sha256(stage / "model.step").hex(),
                "solid_status": res.get("solid_status"),
                "volume_mm3": res.get("volume_mm3"),
                "metrology": res.get("metrology"),
            })
            if args.output.exists() or args.output.is_symlink():
                parser.error("Output directory must not exist")
            stage.rename(args.output)
        print(receipt)
        return 0
    if args.family == "GENERAL_ARBITRARY":
        from .general_reconstruction import reconstruct_arbitrary_scan
        from .reconstruction.errors import GeneralReconstructionError

        args.output.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(
            tempfile.mkdtemp(prefix=".scan2cad-cli-general-", dir=args.output.parent)
        )
        try:
            res = reconstruct_arbitrary_scan(
                args.input, stage, scale_mm=args.scale_mm_per_source_unit
            )
            step_bytes = (stage / "model.step").read_bytes()
            os.replace(stage, args.output)
            stage = None
            print(
                json.dumps(
                    {
                        "status": "INSUFFICIENT_DATA",
                        "output": str(args.output),
                        "step_sha256": hashlib.sha256(step_bytes).hexdigest(),
                        "is_valid": res["is_valid"],
                        "volume_mm3": res["volume_mm3"],
                    }
                )
            )
            return 0
        except (GeneralReconstructionError, ScanError) as exc:
            print(json.dumps({"status": "REFUSED", "code": str(exc)}), file=sys.stderr)
            return 2
        finally:
            if stage is not None and stage.exists():
                shutil.rmtree(stage)
    source_sha = file_sha256(args.input).hex()
    try:
        scan = load_scan(args.input, args.input.suffix[1:].lower())
        pts = scan * args.scale_mm_per_source_unit
        target_family = args.family
        if target_family == "AUTO":
            from .auto_family_classifier import classify_scan_geometry

            pred = classify_scan_geometry(pts)
            target_family = pred["predicted_family"]

        if target_family == "COAXIAL_THROUGH_BORE_SLEEVE":
            proposal = sleeve_proposal(pts)
        elif target_family == "ANGLE_BRACKET_L":
            proposal = bracket_proposal(pts)
        elif target_family == "ORGANIC_SPLINE_PROFILE":
            proposal = fit_spline_profile(pts)
        elif target_family == "STEPPED_ROTARY_SHAFT":
            proposal = shaft_proposal(pts)
        elif target_family == "CIRCULAR_FLANGE_BOLT_CIRCLE":
            from .flange_geometry import flange_proposal, FlangeGeometryError

            proposal = flange_proposal(pts)
        elif target_family == "SWEPT_PIPE_ELBOW":
            from .pipe_geometry import pipe_elbow_proposal, PipeGeometryError

            proposal = pipe_elbow_proposal(pts)
        else:
            proposal = dict(plate_proposal(pts))
    except (
        ScanError,
        GeometryError,
        SplineFittingError,
        ShaftGeometryError,
        FlangeGeometryError,
        PipeGeometryError,
    ) as exc:
        print(json.dumps({"status": "REFUSED", "code": str(exc)}), file=sys.stderr)
        return 2
    # An already acknowledged geometry hypothesis still carries its provenance.
    stage = Path(tempfile.mkdtemp(prefix=".scan2cad-cli-", dir=args.output.parent))
    try:
        source_report = {
            "status": "IMPORTED",
            "source_sha256": source_sha,
            "source_path": args.input.name,
            "point_count": len(scan),
            "scale_mm_per_source_unit": args.scale_mm_per_source_unit,
            "scale_reference_id": args.reference_id,
            "scale_status": "USER_CONFIRMED",
            "sampling": sampling_provenance(
                args.input, args.input.suffix[1:].lower(), len(scan)
            ),
        }
        (stage / "import_report.json").write_text(
            json.dumps(source_report, indent=2) + "\n"
        )
        (stage / "observations.json").write_text(json.dumps(proposal, indent=2) + "\n")
        param_path = stage / "parameters.json"
        param_path.write_text(json.dumps(proposal["parameters"]))
        if getattr(sys, "frozen", False):
            from .cad_worker import main as cad_worker_main

            ret = cad_worker_main(
                [
                    "--params",
                    str(param_path),
                    "--output",
                    str(stage / "cad"),
                    "--family",
                    args.family,
                ]
            )
            if ret != 0:
                return 2
        else:
            env = sanitized_worker_environment()
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scan2cad_recovery.cad_worker",
                    "--params",
                    str(param_path),
                    "--output",
                    str(stage / "cad"),
                    "--family",
                    args.family,
                ],
                cwd=Path(__file__).resolve().parent.parent,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=75,
            )
            if result.returncode != 0:
                print(result.stdout[-1000:], file=sys.stderr)
                return 2
        for name in (
            "model.cad.json",
            "model.py",
            "model.step",
            "model.stl",
            "validation.json",
        ):
            os.replace(stage / "cad" / name, stage / name)
        shutil.rmtree(stage / "cad")
        param_path.unlink()
        if args.binary_ply:
            write_binary_ply(
                stage / "scan.binary.ply", pts, comments=[f"source_sha256 {source_sha}"]
            )
        if args.dxf:
            from .dxf_exporter import export_cad_to_dxf

            export_cad_to_dxf(args.family, proposal["parameters"], stage / "model.dxf")
        if args.report_html:
            from .metrology import evaluate_iso_compliance, generate_html_certificate

            # The CLI has nominal design parameters only. Do not compare a
            # model against itself and present the result as measured evidence.
            eval_res = evaluate_iso_compliance(proposal["parameters"], {})
            html_cert = generate_html_certificate(
                part_id=args.input.name, family=args.family, evaluation=eval_res
            )
            (stage / "metrology_certificate.html").write_text(
                html_cert, encoding="utf-8"
            )
        # Atomic directory publish on the same filesystem. No overwrite.
        os.replace(stage, args.output)
        stage = None
        print(
            json.dumps(
                {
                    "status": "INSUFFICIENT_DATA",
                    "output": str(args.output),
                    "step_sha256": hashlib.sha256(
                        (args.output / "model.step").read_bytes()
                    ).hexdigest(),
                }
            )
        )
        return 0
    finally:
        if stage is not None and stage.exists():
            shutil.rmtree(stage)


if __name__ == "__main__":
    raise SystemExit(main())
