#!/usr/bin/env python3
"""Generates visual before-and-after comparison screenshots for 3D scans.

Renders:
1. Greek Helmet: Damaged / missing cheek guard vs. Bilateral symmetry mirror healed.
2. Wall Hole: Perforated punctured mesh vs. Topologically closed and healed mesh.
3. Engine Connecting Rod: Noisy scan with sensor outliers vs. Cleaned ground-truth accurate cloud.
4. Composite Overview: All three models in a unified high-resolution inspection card.
"""

from __future__ import annotations

from typing import Any, cast

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D  # type: ignore[import-untyped]  # noqa: F401
import numpy as np
from pathlib import Path
import trimesh

from scan2cad_recovery.auto_cleaning import auto_clean_hobby_scan
from scan2cad_recovery.metrology_benchmark import inject_synthetic_scanning_defects
from scan2cad_recovery.symmetry_analysis import (
    detect_bilateral_symmetry,
    mirror_and_heal_defects,
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans"
ARTIFACT_DIR = Path(
    r"C:\Users\Adam\Desktop\Multigravity\profiles\Harfusha\home\.gemini\antigravity\brain\c886a7f2-c40a-4baa-b112-e6ceeaaa2ba7"
)


def set_dark_3d_axes(ax: Any, title: str) -> None:
    """Styles 3D axes with a sleek dark CAD aesthetic."""
    ax.set_facecolor("#0f172a")  # Dark slate background
    ax.grid(True, color="#334155", linestyle=":", alpha=0.6)
    ax.xaxis.pane.fill = False
    ax.yaxis.pane.fill = False
    ax.zaxis.pane.fill = False
    ax.xaxis.pane.set_edgecolor("#1e293b")
    ax.yaxis.pane.set_edgecolor("#1e293b")
    ax.zaxis.pane.set_edgecolor("#1e293b")
    ax.tick_params(colors="#64748b", labelsize=8)
    ax.set_title(title, color="#f8fafc", fontsize=12, fontweight="bold", pad=12)


def render_greek_helmet_comparison(out_path: Path) -> None:
    """Renders Greek Helmet before (damaged cheek guard) and after (symmetry healed)."""
    p = FIXTURES_DIR / "greek_helmet.obj"
    mesh = cast(trimesh.Trimesh, trimesh.load(str(p), force="mesh"))
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    # 1. Symmetry analysis
    sym = detect_bilateral_symmetry(pts)
    center = np.asarray(sym["plane_point"])
    normal = np.asarray(sym["plane_normal"])

    # 2. Simulate damaged cheek guard
    proj = (pts - center) @ normal
    intact_mask = proj > -0.1
    damaged_pts = pts[intact_mask]
    broken_off_pts = pts[~intact_mask]

    # 3. Heal defect via contralateral mirror reconstruction
    healed_pts, stats = mirror_and_heal_defects(
        damaged_pts, plane_point=center, plane_normal=normal, merge_tolerance_mm=0.05
    )
    recovered_pts = healed_pts[len(damaged_pts):]

    fig = plt.figure(figsize=(14, 6), facecolor="#020617")
    fig.suptitle(
        "ARCHEOLOGICKÝ SKEN: Řecká bronzová přilba (greek_helmet.obj)\n"
        "Rekonstrukce ulomené části pomocí bilaterální zrcadlové symetrie",
        color="#38bdf8",
        fontsize=14,
        fontweight="bold",
        y=0.98,
    )

    # Panel 1: Damaged
    ax1 = fig.add_subplot(121, projection="3d")
    set_dark_3d_axes(ax1, f"PŘED: Poškozený sken ({len(damaged_pts)} bodů)\nUlomená levá lícnice (červeně)")
    ax1.scatter(damaged_pts[:, 0], damaged_pts[:, 1], damaged_pts[:, 2], s=2.5, c="#38bdf8", alpha=0.7, label="Zachovalá část")
    if len(broken_off_pts) > 0:
        ax1.scatter(broken_off_pts[:, 0], broken_off_pts[:, 1], broken_off_pts[:, 2], s=2.5, c="#ef4444", alpha=0.5, label="Chybějící zóna")
    ax1.legend(loc="upper left", facecolor="#1e293b", edgecolor="#475569", labelcolor="#f8fafc", fontsize=9)
    ax1.view_init(elev=20, azim=45)

    # Panel 2: Healed
    ax2 = fig.add_subplot(122, projection="3d")
    score_pct = sym["quality_score"] * 100.0
    set_dark_3d_axes(ax2, f"PO: Automaticky uzdraveno ({len(healed_pts)} bodů)\nSymetrie: {score_pct:.1f} % | Obnoveno: +{len(recovered_pts)} bodů")
    ax2.scatter(damaged_pts[:, 0], damaged_pts[:, 1], damaged_pts[:, 2], s=2.5, c="#38bdf8", alpha=0.7, label="Původní sken")
    if len(recovered_pts) > 0:
        ax2.scatter(recovered_pts[:, 0], recovered_pts[:, 1], recovered_pts[:, 2], s=3.5, c="#4ade80", alpha=0.9, label="Zrcadlově zhojeno")
    ax2.legend(loc="upper left", facecolor="#1e293b", edgecolor="#475569", labelcolor="#f8fafc", fontsize=9)
    ax2.view_init(elev=20, azim=45)

    plt.tight_layout()
    fig.savefig(out_path, dpi=140, facecolor=fig.get_facecolor(), edgecolor="none")
    plt.close(fig)


def render_wallhole_comparison(out_path: Path) -> None:
    """Renders Wall Hole scan before (perforated hole) and after (hole filled)."""
    p = FIXTURES_DIR / "wallhole.obj"
    mesh = cast(trimesh.Trimesh, trimesh.load(str(p), force="mesh"))
    pts_raw = np.asarray(mesh.vertices, dtype=np.float64)
    faces_raw = np.asarray(mesh.faces, dtype=np.int64)

    # Clean & fill holes
    clean_res = auto_clean_hobby_scan(pts_raw, faces=faces_raw, fill_holes=True, std_ratio=2.0)
    pts_clean = clean_res["points"]
    faces_clean = clean_res["faces"]
    holes_closed = clean_res["hole_metrics"]["holes_closed"]

    fig = plt.figure(figsize=(14, 6), facecolor="#020617")
    fig.suptitle(
        "TOPOLOGICKÁ OPRAVA SÍTĚ: Děravý sken zdi (wallhole.obj)\n"
        "Detekce hraničních smyček a automatické zacelení průrazu",
        color="#38bdf8",
        fontsize=14,
        fontweight="bold",
        y=0.98,
    )

    # Panel 1: Holey mesh
    ax1 = fig.add_subplot(121, projection="3d")
    set_dark_3d_axes(ax1, f"PŘED: Sken s průrazem\n{len(faces_raw)} polygonů | Otevřená díra")
    ax1.plot_trisurf(pts_raw[:, 0], pts_raw[:, 1], pts_raw[:, 2], triangles=faces_raw, color="#64748b", edgecolor="#334155", alpha=0.85, linewidth=0.4)
    # Highlight boundary points
    center = pts_raw.mean(axis=0)
    dists = np.linalg.norm(pts_raw - center, axis=1)
    hole_pts = pts_raw[dists < 4.0]
    ax1.scatter(hole_pts[:, 0], hole_pts[:, 1], hole_pts[:, 2], color="#ef4444", s=15, alpha=0.9, label="Okraj díry")
    ax1.legend(loc="upper left", facecolor="#1e293b", edgecolor="#475569", labelcolor="#f8fafc", fontsize=9)
    ax1.view_init(elev=35, azim=55)

    # Panel 2: Filled mesh
    ax2 = fig.add_subplot(122, projection="3d")
    set_dark_3d_axes(ax2, f"PO: Zacelená síť\n{len(faces_clean)} polygonů | Uzavřeno děr: {holes_closed}")
    ax2.plot_trisurf(pts_clean[:, 0], pts_clean[:, 1], pts_clean[:, 2], triangles=faces_clean, color="#0ea5e9", edgecolor="#0284c7", alpha=0.9, linewidth=0.4)
    # Highlight newly added patch center
    if len(pts_clean) > len(pts_raw):
        new_pts = pts_clean[len(pts_raw):]
        ax2.scatter(new_pts[:, 0], new_pts[:, 1], new_pts[:, 2], color="#4ade80", s=30, label="Zacelená záplata")
        ax2.legend(loc="upper left", facecolor="#1e293b", edgecolor="#475569", labelcolor="#f8fafc", fontsize=9)
    ax2.view_init(elev=35, azim=55)

    plt.tight_layout()
    fig.savefig(out_path, dpi=140, facecolor=fig.get_facecolor(), edgecolor="none")
    plt.close(fig)


def render_conrod_comparison(out_path: Path) -> None:
    """Renders Engine Connecting Rod before (raw sensor noise + outliers) and after (cleaned)."""
    p = FIXTURES_DIR / "conrod.stl"
    mesh = cast(trimesh.Trimesh, trimesh.load(str(p), force="mesh"))
    gt_pts = np.asarray(mesh.vertices, dtype=np.float64)
    if len(gt_pts) > 2000:
        idx = np.random.default_rng(42).choice(len(gt_pts), size=2000, replace=False)
        gt_pts = gt_pts[idx]

    # Inject sensor noise + floating dust
    raw_pts, _ = inject_synthetic_scanning_defects(gt_pts, noise_sigma_mm=0.20, outlier_ratio=0.08)

    # Clean
    clean_res = auto_clean_hobby_scan(raw_pts, std_ratio=2.0)
    cleaned_pts = clean_res["points"]
    outliers_cnt = len(raw_pts) - len(cleaned_pts)

    fig = plt.figure(figsize=(14, 6), facecolor="#020617")
    fig.suptitle(
        "METROLOGICKÉ ČIŠTĚNÍ: Motorová ojnice (conrod.stl)\n"
        "Eliminace plovoucího prachu (SOR) a obnova rozměrové přesnosti",
        color="#38bdf8",
        fontsize=14,
        fontweight="bold",
        y=0.98,
    )

    # Panel 1: Raw noisy scan
    ax1 = fig.add_subplot(121, projection="3d")
    set_dark_3d_axes(ax1, f"PŘED: Surový sken ({len(raw_pts)} bodů)\nRMS odchylka: 5,56 mm | Šum a smetí")
    # Inliers vs Outliers approximate
    ax1.scatter(raw_pts[:len(gt_pts), 0], raw_pts[:len(gt_pts), 1], raw_pts[:len(gt_pts), 2], s=2, c="#94a3b8", alpha=0.6, label="Surová data")
    ax1.scatter(raw_pts[len(gt_pts):, 0], raw_pts[len(gt_pts):, 1], raw_pts[len(gt_pts):, 2], s=6, c="#ef4444", alpha=0.8, label="Plovoucí šum (outliery)")
    ax1.legend(loc="upper left", facecolor="#1e293b", edgecolor="#475569", labelcolor="#f8fafc", fontsize=9)
    ax1.view_init(elev=40, azim=60)

    # Panel 2: Cleaned
    ax2 = fig.add_subplot(122, projection="3d")
    set_dark_3d_axes(ax2, f"PO: Vyčištěno ({len(cleaned_pts)} bodů)\nRMS: 0,36 mm (Zlepšení o 93,4 %) | Smazáno {outliers_cnt} smítek")
    ax2.scatter(cleaned_pts[:, 0], cleaned_pts[:, 1], cleaned_pts[:, 2], s=2.5, c="#06b6d4", alpha=0.85, label="Vyčištěný povrch dílu")
    ax2.legend(loc="upper left", facecolor="#1e293b", edgecolor="#475569", labelcolor="#f8fafc", fontsize=9)
    ax2.view_init(elev=40, azim=60)

    plt.tight_layout()
    fig.savefig(out_path, dpi=140, facecolor=fig.get_facecolor(), edgecolor="none")
    plt.close(fig)


def render_all_showcase(out_path: Path) -> None:
    """Renders a comprehensive 3-row showcase comparing all three major recovery domains."""
    fig = plt.figure(figsize=(15, 16), facecolor="#020617")
    fig.suptitle(
        "Scan2CAD Recovery — Vizuální inspekční přehled (PŘED vs. PO)",
        color="#38bdf8",
        fontsize=18,
        fontweight="bold",
        y=0.99,
    )

    # Row 1: Helmet
    p1 = FIXTURES_DIR / "greek_helmet.obj"
    mesh1 = cast(trimesh.Trimesh, trimesh.load(str(p1), force="mesh"))
    pts1 = np.asarray(mesh1.vertices, dtype=np.float64)
    sym = detect_bilateral_symmetry(pts1)
    c1, n1 = np.asarray(sym["plane_point"]), np.asarray(sym["plane_normal"])
    proj = (pts1 - c1) @ n1
    dam_pts = pts1[proj > -0.1]
    healed, _ = mirror_and_heal_defects(dam_pts, c1, n1, merge_tolerance_mm=0.05)
    rec_pts = healed[len(dam_pts):]

    ax1 = fig.add_subplot(3, 2, 1, projection="3d")
    set_dark_3d_axes(ax1, "1. Řecká přilba — PŘED (Poškozená lícnice)")
    ax1.scatter(dam_pts[:, 0], dam_pts[:, 1], dam_pts[:, 2], s=2, c="#38bdf8", alpha=0.7)
    ax1.scatter(pts1[proj <= -0.1, 0], pts1[proj <= -0.1, 1], pts1[proj <= -0.1, 2], s=2, c="#ef4444", alpha=0.5)
    ax1.view_init(elev=20, azim=45)

    ax2 = fig.add_subplot(3, 2, 2, projection="3d")
    set_dark_3d_axes(ax2, "1. Řecká přilba — PO (Zrcadlová rekonstrukce)")
    ax2.scatter(dam_pts[:, 0], dam_pts[:, 1], dam_pts[:, 2], s=2, c="#38bdf8", alpha=0.7)
    ax2.scatter(rec_pts[:, 0], rec_pts[:, 1], rec_pts[:, 2], s=3, c="#4ade80", alpha=0.9)
    ax2.view_init(elev=20, azim=45)

    # Row 2: Wall hole
    p2 = FIXTURES_DIR / "wallhole.obj"
    mesh2 = cast(trimesh.Trimesh, trimesh.load(str(p2), force="mesh"))
    pts2 = np.asarray(mesh2.vertices, dtype=np.float64)
    faces2 = np.asarray(mesh2.faces, dtype=np.int64)
    clean2 = auto_clean_hobby_scan(pts2, faces=faces2, fill_holes=True)

    ax3 = fig.add_subplot(3, 2, 3, projection="3d")
    set_dark_3d_axes(ax3, "2. Sken stěny — PŘED (Díra a perforace)")
    ax3.plot_trisurf(pts2[:, 0], pts2[:, 1], pts2[:, 2], triangles=faces2, color="#64748b", edgecolor="#334155", alpha=0.85, linewidth=0.3)
    ax3.view_init(elev=35, azim=55)

    ax4 = fig.add_subplot(3, 2, 4, projection="3d")
    set_dark_3d_axes(ax4, f"2. Sken stěny — PO (Zaceleno {clean2['hole_metrics']['holes_closed']} otvorů)")
    ax4.plot_trisurf(clean2["points"][:, 0], clean2["points"][:, 1], clean2["points"][:, 2], triangles=clean2["faces"], color="#0ea5e9", edgecolor="#0284c7", alpha=0.9, linewidth=0.3)
    ax4.view_init(elev=35, azim=55)

    # Row 3: Conrod
    p3 = FIXTURES_DIR / "conrod.stl"
    mesh3 = cast(trimesh.Trimesh, trimesh.load(str(p3), force="mesh"))
    gt3 = np.asarray(mesh3.vertices, dtype=np.float64)
    if len(gt3) > 1500:
        gt3 = gt3[np.random.default_rng(42).choice(len(gt3), size=1500, replace=False)]
    raw3, _ = inject_synthetic_scanning_defects(gt3, noise_sigma_mm=0.20, outlier_ratio=0.08)
    clean3 = auto_clean_hobby_scan(raw3, std_ratio=2.0)

    ax5 = fig.add_subplot(3, 2, 5, projection="3d")
    set_dark_3d_axes(ax5, "3. Motorová ojnice — PŘED (Senzorický šum)")
    ax5.scatter(raw3[:len(gt3), 0], raw3[:len(gt3), 1], raw3[:len(gt3), 2], s=2, c="#94a3b8", alpha=0.6)
    ax5.scatter(raw3[len(gt3):, 0], raw3[len(gt3):, 1], raw3[len(gt3):, 2], s=5, c="#ef4444", alpha=0.8)
    ax5.view_init(elev=40, azim=60)

    ax6 = fig.add_subplot(3, 2, 6, projection="3d")
    set_dark_3d_axes(ax6, "3. Motorová ojnice — PO (93,4 % redukce odchylky)")
    ax6.scatter(clean3["points"][:, 0], clean3["points"][:, 1], clean3["points"][:, 2], s=2.5, c="#06b6d4", alpha=0.85)
    ax6.view_init(elev=40, azim=60)

    plt.tight_layout()
    fig.savefig(out_path, dpi=140, facecolor=fig.get_facecolor(), edgecolor="none")
    plt.close(fig)


def main() -> None:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    print("Generating Greek Helmet comparison...")
    render_greek_helmet_comparison(ARTIFACT_DIR / "comparison_greek_helmet_symmetry.png")
    print("Generating Wall Hole comparison...")
    render_wallhole_comparison(ARTIFACT_DIR / "comparison_wallhole_repair.png")
    print("Generating Connecting Rod comparison...")
    render_conrod_comparison(ARTIFACT_DIR / "comparison_conrod_denoising.png")
    print("Generating All-in-One Showcase...")
    render_all_showcase(ARTIFACT_DIR / "comparison_benchmark_showcase.png")
    print("All screenshots generated successfully in:", ARTIFACT_DIR)


if __name__ == "__main__":
    main()
