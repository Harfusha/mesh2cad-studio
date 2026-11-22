#!/usr/bin/env python3
"""Automated Fetcher and Verifier for Open 3D Scan & CAD Benchmark Datasets.

Maintains reference benchmark scans in `fixtures/real_scans` with verified
cryptographic checksums (SHA256) for offline-first testing and E2E benchmarking.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import urllib.request
from pathlib import Path

logger = logging.getLogger("benchmark_fetcher")

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans"

BENCHMARK_MODELS: dict[str, dict[str, str]] = {
    "bunny.ply": {
        "description": "Stanford 3D Scanning Repository - Bunny laser range scan",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/bunny.ply",
        "sha256": "442bdd8f35bf107005424bbd60100358cd57fa4711640766a5802a17d58f98ad",
        "category": "organic_scan",
    },
    "fandisk.ply": {
        "description": "CAD Fandisk benchmark scan mesh (mechanical surfaces, sharp edges)",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/fandisk.obj",
        "sha256": "2ed116478fd2262a0b5ab44b4de453abe268999c486e9af7049a28ce16f5ff34",
        "category": "mechanical_mesh",
    },
    "fandisk.step": {
        "description": "CAD Fandisk ground truth exact B-Rep STEP solid",
        "url": "",  # Bundled in repo fixtures
        "sha256": "d106af2f0d7a12aa7f6c9b2f1d5255c1f15db163088958c1312f99289596f2f7",
        "category": "mechanical_cad_ground_truth",
    },
    "featuretype.stl": {
        "description": "NIST CAD Benchmark part with complex prismatic features, bosses, holes, fillets",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/featuretype.STL",
        "sha256": "c9946c4bb8034cd43522526a2f325200e2d2322a0c7258f848a81f00e418dab3",
        "category": "mechanical_prismatic",
    },
    "cycloidal.ply": {
        "description": "Precision cycloidal reduction gear mesh scan",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/cycloidal.ply",
        "sha256": "d10f336ff4c4ca7f2c262b1fd880a2ac2bbe1ea60c072951f3f5003986481e5a",
        "category": "mechanical_gear",
    },
    "octagonal_pocket.stl": {
        "description": "Machined octagonal pocket CAD benchmark geometry",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/octagonal_pocket.stl",
        "sha256": "5dcb9243f154cdd2bb50842bc7bee8bd38dad6c8033aa4399a0d231211c6947e",
        "category": "mechanical_pocket",
    },
    "fuze.ply": {
        "description": "High-density scan of mechanical artillery fuze with internal bore and thread geometry",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/fuze.ply",
        "sha256": "48331230eb7aa9b7871ea5845dce133f4ad7bf6d923382d1b2eef6110bbd686d",
        "category": "mechanical_scan",
    },
    "suzanne.ply": {
        "description": "Complex organic sculpt mesh benchmark (Suzanne monkey)",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/suzanne.ply",
        "sha256": "08ba5aad744d2963f1462d35861c3a4fb627e6780e63bbedc50faee5b79685a5",
        "category": "organic_mesh",
    },
    "20mm-xyz-cube.stl": {
        "description": "Standard 3D printer calibration cube with exact ground truth dimensions (20x20x20mm)",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/20mm-xyz-cube.stl",
        "sha256": "22605742d8305430f1d803fc74cbe222333a9a6903339572171cd6b8b16c4d6c",
        "category": "metrology_calibration",
    },
    "conrod.stl": {
        "description": "Automotive engine connecting rod (ojnice) with dual cylindrical bores and neck",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/conrod.stl",
        "sha256": "a9ce921371c388b4344bc53b548a27aa85f941ee8f53b31728c7fd57b506a53f",
        "category": "mechanical_engine_part",
    },
    "screwdriver.ply": {
        "description": "Consumer handheld screwdriver scan with ergonomic handle and steel cylindrical shaft",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/screwdriver.ply",
        "sha256": "1906a2697fd8b394ced985e8354a723cde99c9dc47083b52142a0042721b9e2c",
        "category": "tool_scan",
    },
    "many_small_holes.ply": {
        "description": "Realistic 3D surface scan with small occlusion holes and sensor artifacts for hole filling benchmark",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/many_small_holes.ply",
        "sha256": "cc0e70f0d646cd9f5c6a0c2e380e02960772f1eb2ca36c2ece99a2221024b4d0",
        "category": "hole_repair_benchmark",
    },
    "teapot.stl": {
        "description": "Iconic Utah Teapot benchmark geometry with revolute body, handle, and spout",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/teapot.stl",
        "sha256": "2c0c36eba0f33d0f10429e9f7e06bf34fa3df0bc9ee1082fd32eb89cd483e9b6",
        "category": "curved_benchmark",
    },
    "tube.obj": {
        "description": "Hollow concentric cylindrical tube CAD geometry for bore and wall thickness metrology",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/tube.obj",
        "sha256": "933aa18c58fb88adcb6ce36fdfa418e59902b54519a99e35f17ccdc107d01506",
        "category": "concentric_tube",
    },
    "greek_helmet.obj": {
        "description": "Ancient Greek bronze helmet 3D scan with exact bilateral reflection symmetry",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/greek_helmet.obj",
        "sha256": "6b19ccac9b2a42878d4f28c54ddd5bb9b11da8c9b2223beb9566611d854935ea",
        "category": "symmetric_benchmark",
    },
    "chair_model.obj": {
        "description": "Bilateral mirror symmetric furniture CAD model with planar and curved elements",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/chair_model.obj",
        "sha256": "7707885a613f733749912dc182ab7172b7498e5fe62810bb1951017612fb8b05",
        "category": "symmetric_benchmark",
    },
    "mirror.ply": {
        "description": "Pure geometric planar reflection symmetry benchmark mesh",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/mirror.ply",
        "sha256": "83fb7ba5bf4c73f987bb50d0dc7a52cb7ef287a6ec8c3b82204d4c25263e6538",
        "category": "symmetric_benchmark",
    },
    "non_manif_hole.ply": {
        "description": "Defective real surface scan with severe non-manifold edges and open boundary holes",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/non_manif_hole.ply",
        "sha256": "db3e907ca1eff89e1b76fb17405a4ffdc7d559323f586a50d2d96dd6e32af333",
        "category": "holey_defect",
    },
    "wallhole.obj": {
        "description": "Surface mesh with through-wall puncture hole defect for hole healing verification",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/wallhole.obj",
        "sha256": "1fbc5796c69f440c9f1e4052d3044095e9ec742a92cac4f909c7301f39c4e654",
        "category": "holey_defect",
    },
    "casting.off": {
        "description": "Industrial raw sand casting scan with complex internal voids, porosity, and rough draft",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/casting.off",
        "sha256": "5bd607defa673092e2864c0ec96d44f6b12f06d61546a0f1e8d0d64cce165233",
        "category": "industrial_casting",
    },
    "multi.ply": {
        "description": "Disconnected multi-body cluster mesh with isolated floating components",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/multi.ply",
        "sha256": "e180441dab6476101f915704083990f8aff3904fed0f4939bebe3235660f77c9",
        "category": "cluster_noise",
    },
}


def compute_sha256(path: Path) -> str:
    """Computes the hex SHA256 digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def verify_benchmarks(target_dir: Path = FIXTURES_DIR) -> dict[str, bool]:
    """Verifies SHA256 checksums of all benchmark models in target_dir."""
    results: dict[str, bool] = {}
    for filename, meta in BENCHMARK_MODELS.items():
        p = target_dir / filename
        if not p.is_file():
            results[filename] = False
            continue
        actual_hash = compute_sha256(p)
        expected_hash = meta["sha256"]
        results[filename] = actual_hash.lower() == expected_hash.lower()
    return results


def fetch_benchmarks(
    target_dir: Path = FIXTURES_DIR,
    force: bool = False,
    timeout_sec: float = 30.0,
) -> dict[str, str]:
    """Downloads missing or corrupted benchmark models into target_dir."""
    target_dir.mkdir(parents=True, exist_ok=True)
    status: dict[str, str] = {}

    for filename, meta in BENCHMARK_MODELS.items():
        p = target_dir / filename
        url = meta.get("url")

        if p.is_file() and not force:
            actual_hash = compute_sha256(p)
            if actual_hash.lower() == meta["sha256"].lower():
                status[filename] = "VERIFIED_EXISTING"
                continue

        if not url:
            status[filename] = "NO_REMOTE_URL_BUNDLED_ONLY"
            continue

        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Scan2CAD-BenchmarkFetcher/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp, open(p, "wb") as f:
                f.write(resp.read())

            actual_hash = compute_sha256(p)
            if actual_hash.lower() == meta["sha256"].lower():
                status[filename] = "DOWNLOADED_AND_VERIFIED"
            else:
                status[filename] = f"CHECKSUM_MISMATCH: {actual_hash} != {meta['sha256']}"
        except Exception as exc:
            status[filename] = f"DOWNLOAD_FAILED: {exc}"

    return status


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and verify benchmark scans.")
    parser.add_argument("--verify", action="store_true", help="Verify existing benchmark files")
    parser.add_argument("--fetch", action="store_true", help="Download missing benchmark files")
    parser.add_argument("--force", action="store_true", help="Force re-download even if files exist")
    parser.add_argument("--target-dir", type=Path, default=FIXTURES_DIR, help="Target directory")
    args = parser.parse_args()

    if args.fetch:
        print(f"Fetching benchmarks into {args.target_dir}...")
        results = fetch_benchmarks(args.target_dir, force=args.force)
        print(json.dumps(results, indent=2))
        return 0

    print(f"Verifying benchmarks in {args.target_dir}...")
    verified = verify_benchmarks(args.target_dir)
    print(json.dumps(verified, indent=2))
    all_ok = all(verified.values())
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
