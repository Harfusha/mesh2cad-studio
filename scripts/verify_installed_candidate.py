"""Install a candidate wheel offline into an isolated venv and exercise its PLY path."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--browser-executable", type=Path)
    parser.add_argument("--browser-build", action="store_true")
    parser.add_argument("--browser-closed-build", action="store_true")
    args = parser.parse_args()
    if (
        args.browser_build or args.browser_closed_build
    ) and not args.browser_executable:
        parser.error("Browser build checks require --browser-executable")
    if args.browser_build and args.browser_closed_build:
        parser.error("Choose one browser build scenario")
    wheel = args.wheel.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    code = """
import hashlib, json, sys
from pathlib import Path
from scan2cad_recovery import importers, preview_worker, runtime_identity, rust_geometry
lib = rust_geometry._get_rust_lib()
triangle = getattr(lib, 's2c_rust_validate_ascii_ply_triangles', None) if lib else None
vertex = getattr(lib, 's2c_rust_validate_ascii_ply_vertices', None) if lib else None
extractor = getattr(lib, 's2c_rust_extract_ascii_ply_triangles', None) if lib else None
if triangle is None or vertex is None:
    raise RuntimeError('Installed Rust PLY exports unavailable')
triangle_calls, vertex_calls, extract_calls = [], [], []
def observed_triangle(*args):
    value = triangle(*args); triangle_calls.append(value); return value
def observed_vertex(*args):
    value = vertex(*args); vertex_calls.append(value); return value
def observed_extract(*args):
    value = extractor(*args); extract_calls.append(value); return value
lib.s2c_rust_validate_ascii_ply_triangles = observed_triangle
lib.s2c_rust_validate_ascii_ply_vertices = observed_vertex
if extractor is not None: lib.s2c_rust_extract_ascii_ply_triangles = observed_extract
if sys.argv[1] == 'fallback':
    rust_geometry._get_rust_lib = lambda: None
workspace = Path(sys.argv[2])
status = preview_worker.main(['--source', str(workspace / 'bunny.ply'), '--kind', 'ply', '--scale', '1', '--max-points', '2500', '--output', str(workspace / (sys.argv[1] + '.json')), '--workspace-root', str(workspace)])
capture_calls = []; old_ply_loader = preview_worker.load_ply_for_preview
def observed_ply_loader(path):
    points, faces = old_ply_loader(path); capture_calls.append(None if faces is None else len(faces)); return points, faces
preview_worker.load_ply_for_preview = observed_ply_loader
mesh_preview = preview_worker.preview(workspace / 'bunny.ply', 'ply', 1.0, 120, max_mesh_faces=150000)
if capture_calls != ([None] if sys.argv[1] == 'fallback' else [69451]): raise RuntimeError('Installed PLY capture dispatch failed')
if (sys.argv[1] == 'fallback' and extract_calls) or (sys.argv[1] == 'rust' and extractor is not None and (not extract_calls or not all(extract_calls))): raise RuntimeError('Installed fused PLY extraction failed')
mesh_hash = hashlib.sha256(json.dumps(mesh_preview, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
before = len(triangle_calls)
counts = importers._ply_intake_counts(workspace / 'bunny.ply')
print(json.dumps({'status': status, 'metadata': runtime_identity._build_metadata(), 'module': rust_geometry.__file__, 'dll': str(rust_geometry._find_rust_library()), 'triangle_calls': triangle_calls, 'vertex_calls': vertex_calls, 'metadata_calls': triangle_calls[before:], 'counts': counts, 'capture_calls': capture_calls, 'extract_calls': extract_calls, 'mesh_hash': mesh_hash}))
"""
    http_code = """
import hashlib, inspect, json, statistics, struct, sys, time
from html.parser import HTMLParser
from pathlib import Path
from fastapi.testclient import TestClient
from scan2cad_recovery import importers, quest_workspace_api, rust_geometry
from scan2cad_recovery.api import create_app
from scan2cad_recovery.routes import scans
workspace = Path(sys.argv[1])
payload = (workspace / 'bunny.ply').read_bytes()
app = create_app(workspace / 'http-workspace', token='T' * 48)
lib = rust_geometry._get_rust_lib()
triangle = getattr(lib, 's2c_rust_validate_ascii_ply_triangles', None) if lib else None
vertex = getattr(lib, 's2c_rust_validate_ascii_ply_vertices', None) if lib else None
if triangle is None or vertex is None: raise RuntimeError('Installed PLY exports unavailable')
triangle_calls, vertex_calls, metadata_calls, points = [], [], [], []
pack_times = []
original_pack = quest_workspace_api.pack_vr_preview
def observe_pack(*args, **kwargs):
    started = time.perf_counter()
    try: return original_pack(*args, **kwargs)
    finally: pack_times.append((time.perf_counter() - started) * 1000)
quest_workspace_api.pack_vr_preview = observe_pack
def observe_triangle(*args):
    value = triangle(*args); triangle_calls.append(value); return value
def observe_vertex(*args):
    value = vertex(*args); vertex_calls.append(value); return value
lib.s2c_rust_validate_ascii_ply_triangles = observe_triangle
lib.s2c_rust_validate_ascii_ply_vertices = observe_vertex
original_load, original_metadata = scans.load_scan, scans.scan_intake_metadata
def observe_load(*args, **kwargs):
    value = original_load(*args, **kwargs); points.append(hashlib.sha256(value.tobytes()).hexdigest()); return value
def observe_metadata(*args, **kwargs):
    before = len(triangle_calls); value = original_metadata(*args, **kwargs); metadata_calls.append(triangle_calls[before:]); return value
scans.load_scan, scans.scan_intake_metadata = observe_load, observe_metadata
reference, summary, quest_reference, quest_metrics = None, {}, None, {}
with TestClient(app, base_url='http://127.0.0.1', headers={'Authorization': 'Bearer ' + 'T' * 48}) as client:
    entry = client.get('/studio'); entry.raise_for_status()
    blocked = client.post('/api/v1/projects', json={'name': 'Missing origin'})
    if blocked.status_code != 403 or blocked.json().get('error', {}).get('code') != 'ORIGIN_REQUIRED': raise RuntimeError('Studio origin guard failed')
    client.headers['Origin'] = 'http://127.0.0.1'
    class Assets(HTMLParser):
        def __init__(self): super().__init__(); self.paths = []
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            value = attrs.get('src') if tag == 'script' else attrs.get('href') if tag == 'link' and attrs.get('rel') == 'stylesheet' else None
            if value and value.startswith('/studio/'): self.paths.append(value)
    assets = Assets(); assets.feed(entry.text)
    if '/studio/dist/app.js' not in assets.paths or not assets.paths: raise RuntimeError('Installed Studio assets are missing')
    installed_web = Path(sys.prefix) / 'share' / 'scan2cad' / 'web'
    for path in sorted(set(assets.paths)):
        response = client.get(path); response.raise_for_status()
        installed_file = (installed_web / path.removeprefix('/studio/')).resolve()
        if not installed_file.is_relative_to(installed_web.resolve()) or response.content != installed_file.read_bytes(): raise RuntimeError('Studio asset does not match installed wheel')
    for mode in ('fallback', 'rust'):
        rust_geometry._get_rust_lib = (lambda: None) if mode == 'fallback' else (lambda: lib)
        before_triangle, before_vertex = len(triangle_calls), len(vertex_calls)
        project = client.post('/api/v1/projects', json={'name': 'Installed ' + mode}); project.raise_for_status()
        project_id = project.json()['id']
        response = client.post(f'/api/v1/projects/{project_id}/upload?expected_revision=0&filename=scan.ply', content=payload, headers={'Content-Type': 'application/octet-stream'}); response.raise_for_status()
        result = response.json()
        saved = workspace / 'http-workspace' / 'project_files' / project_id / 'raw' / (result['asset_id'] + '.ply')
        if saved.read_bytes() != payload: raise RuntimeError('Uploaded bytes changed')
        evidence = (points[-1], result['sha256'], result['point_count'], result['intake_metadata'])
        groups = [triangle_calls[before_triangle:], vertex_calls[before_vertex:], metadata_calls[-1]]
        if (mode == 'fallback' and any(groups)) or (mode == 'rust' and any(not group or not all(group) for group in groups)):
            raise RuntimeError('Installed HTTP native dispatch failed')
        if reference is not None and evidence != reference: raise RuntimeError('Installed HTTP result changed')
        reference = evidence
        summary[mode] = [len(group) for group in groups]
        asset_id = result['asset_id']
        quest_url = f'/api/v1/projects/{project_id}/quest/source-preview?asset_id={asset_id}&max_points=120'
        uncalibrated = client.get(quest_url); uncalibrated.raise_for_status()
        if uncalibrated.json().get('status') != 'SCALE_REQUIRED' or uncalibrated.json().get('xyz_mm') != []: raise RuntimeError('Quest preview did not require calibration')
        calibration = client.post(f'/api/v1/projects/{project_id}/calibrate', json={'expected_revision': result['revision'], 'asset_id': asset_id, 'scale_mm_per_source_unit': 1.0, 'reference_id': 'synthetic-test-units', 'user_confirmed': True}); calibration.raise_for_status()
        started = time.perf_counter(); overlay = client.get(quest_url); overlay_ms = (time.perf_counter() - started) * 1000; overlay.raise_for_status(); overlay = overlay.json()
        desktop = client.get(f'/api/v1/projects/{project_id}/assets/{asset_id}/preview?max_points=120&scan_frame=true'); desktop.raise_for_status(); desktop = desktop.json()
        if overlay.get('status') != 'PREVIEW_ONLY' or overlay.get('units') != 'mm' or overlay.get('geometry_changed') is not False or overlay.get('metrology_certified') is not False: raise RuntimeError('Quest overlay contract changed')
        if overlay.get('point_count') != 120 or overlay.get('xyz_mm') != [float(v) for point in desktop['display_points'] for v in point]: raise RuntimeError('Quest overlay differs from desktop preview')
        if overlay.get('source_sha256') != result['sha256']: raise RuntimeError('Quest source identity changed')
        before_pack = len(pack_times); started = time.perf_counter(); model = client.get(f'/api/v1/projects/{project_id}/quest/workspace/models/source/{asset_id}?max_points=120'); model_ms = (time.perf_counter() - started) * 1000; model.raise_for_status(); model_bytes = len(model.content); model = model.json()
        if len(pack_times) != before_pack + 1: raise RuntimeError('Quest packing instrumentation failed')
        if model.get('schema') != 'scan2cad.vr.model.v1' or model.get('model_type') != 'SOURCE_SCAN' or model.get('units') != 'mm' or model.get('geometry_changed') is not False or model.get('metrology_certified') is not False: raise RuntimeError('Quest workspace model contract changed')
        if len(model['xyz_points']) != model['point_count'] * 3 or len(model['xyz_vertices']) != model['vertex_count'] * 3 or len(model['triangle_indices']) != model['triangle_count'] * 3: raise RuntimeError('Quest geometry payload is malformed')
        revision = client.get(f'/api/v1/projects/{project_id}'); revision.raise_for_status()
        if revision.json()['revision'] != calibration.json()['revision']: raise RuntimeError('Quest preview modified project')
        quest_evidence = (overlay['xyz_mm'], model['xyz_points'], model['xyz_vertices'], model['triangle_indices'])
        quest_hash = hashlib.sha256(json.dumps(quest_evidence, separators=(',', ':')).encode()).hexdigest()
        if quest_reference is not None and quest_hash != quest_reference: raise RuntimeError('Quest preview differs between projects')
        quest_reference = quest_hash
        quest_metrics[mode] = {'overlay_ms': overlay_ms, 'model_ms': model_ms, 'model_bytes': model_bytes, 'pack_ms': pack_times[-1]}
    code = inspect.getsource(importers.read_ply_with_metadata)
    if 'sum(prop[0] == "list" for prop in props) == 1' not in code: raise RuntimeError('Installed binary PLY scalar batch branch missing')
    marker = 'and element["name"] == "face"'
    if code.count(marker) != 1: raise RuntimeError('Installed binary PLY batch branch missing')
    namespace = dict(vars(importers)); exec(compile(code.replace(marker, 'and False ' + marker, 1), importers.__file__, 'exec'), namespace)
    expected_points, _ = namespace['read_ply_with_metadata'](workspace / 'cycloidal.ply')
    project = client.post('/api/v1/projects', json={'name': 'Binary colored PLY'}); project.raise_for_status(); project_id = project.json()['id']
    response = client.post(f'/api/v1/projects/{project_id}/upload?expected_revision=0&filename=cycloidal.ply', content=(workspace / 'cycloidal.ply').read_bytes(), headers={'Content-Type': 'application/octet-stream'}); response.raise_for_status()
    if response.json()['point_count'] != len(expected_points) or points[-1] != hashlib.sha256(expected_points.tobytes()).hexdigest(): raise RuntimeError('Binary colored PLY upload differs from scalar parser')
    truncated = workspace / 'truncated-cycloidal.ply'; truncated.write_bytes((workspace / 'cycloidal.ply').read_bytes()[:-1])
    truncated_metadata = importers.scan_intake_metadata(truncated, 'ply')
    if truncated_metadata['triangle_count'] is not None or truncated_metadata['triangle_count_status'] != 'UNAVAILABLE': raise RuntimeError('Truncated face metadata accepted')
    summary['binary_colored_ply'] = {'points': len(expected_points), 'parity': True, 'truncation_unavailable': True}
    project = client.post('/api/v1/projects', json={'name': 'CAD preview parity'}); project.raise_for_status(); project_id = project.json()['id']
    upload = client.post(f'/api/v1/projects/{project_id}/upload?expected_revision=0&filename=plate.ply', content=(workspace / 'plate.ply').read_bytes(), headers={'Content-Type': 'application/octet-stream'}); upload.raise_for_status(); asset_id = upload.json()['asset_id']
    calibration = client.post(f'/api/v1/projects/{project_id}/calibrate', json={'expected_revision': upload.json()['revision'], 'asset_id': asset_id, 'scale_mm_per_source_unit': 1.0, 'reference_id': 'synthetic-plate-units', 'user_confirmed': True}); calibration.raise_for_status()
    proposal = client.post(f'/api/v1/projects/{project_id}/analyze', json={'expected_revision': calibration.json()['revision'], 'asset_id': asset_id, 'family': 'PLATE_FOUR_HOLES'}); proposal.raise_for_status()
    build = client.post(f'/api/v1/projects/{project_id}/cad/build', json={'expected_revision': proposal.json()['revision'], 'asset_id': asset_id, 'proposal_id': proposal.json()['proposal_id'], 'length': 80.0, 'width': 40.0, 'thickness': 5.0, 'hole_diameter': 5.0, 'pitch_x': 50.0, 'pitch_y': 24.0, 'user_confirmed': True}); build.raise_for_status()
    candidate_id = build.json()['candidate_id']
    from scan2cad_recovery import cad_compiler, viewer_preview
    cad_stages = {'compile': [], 'bindings': [], 'tessellate': [], 'sample': []}
    def timed(fn, name):
        def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try: return fn(*args, **kwargs)
            finally: cad_stages[name].append((time.perf_counter() - started) * 1000)
        return wrapper
    cad_compiler.CadCompiler.compile_geometry = timed(cad_compiler.CadCompiler.compile_geometry, 'compile')
    cad_compiler.CadCompiler.feature_face_bindings = timed(cad_compiler.CadCompiler.feature_face_bindings, 'bindings')
    direct_tessellate = viewer_preview.tessellate_brep_for_viewer
    viewer_preview.tessellate_brep_for_viewer = timed(direct_tessellate, 'tessellate')
    viewer_preview.sample_mesh_for_viewer = timed(viewer_preview.sample_mesh_for_viewer, 'sample')
    started = time.perf_counter(); pc_cad = client.get(f'/api/v1/projects/{project_id}/cad/candidates/{candidate_id}/preview?max_points=500'); pc_cad_ms = (time.perf_counter() - started) * 1000; pc_cad.raise_for_status(); pc_cad = pc_cad.json()
    started = time.perf_counter(); quest_cad = client.get(f'/api/v1/projects/{project_id}/quest/workspace/models/cad/{candidate_id}?max_points=500'); quest_cad_ms = (time.perf_counter() - started) * 1000; quest_cad.raise_for_status(); quest_cad = quest_cad.json()
    if quest_cad != original_pack(pc_cad, model_type='CAD_CANDIDATE', model_id=candidate_id): raise RuntimeError('Installed CAD/Quest preview parity failed')
    if not any(item['parameter_key'] == 'hole_diameter' for item in quest_cad['display_face_bindings']): raise RuntimeError('Installed CAD/Quest lost hole binding')
    cad_stage_snapshot = {key: values[:] for key, values in cad_stages.items()}
    code = inspect.getsource(direct_tessellate)
    start = '        face.mesh(0.1, 0.1)\\n'
    end = '        offset = len(vertices)\\n'
    before, tail = code.split(start, 1); _, after = tail.split(end, 1)
    old_code = (before + '        face_vertices, face_triangles = face.tessellate(0.1)\\n' + '        if len(triangles) + len(face_triangles) > 250_000:\\n            raise ValueError("VIEWER_BREP_TRIANGLE_LIMIT")\\n' + end + after).replace('vertices.extend(face_vertices)', 'vertices.extend(vertex.toTuple() for vertex in face_vertices)')
    namespace = dict(vars(viewer_preview)); exec(compile(old_code, viewer_preview.__file__, 'exec'), namespace)
    old_tessellate = namespace['tessellate_brep_for_viewer']
    paired_ms = {'baseline': [], 'direct': []}
    for iteration in range(7):
        order = (('baseline', old_tessellate), ('direct', direct_tessellate))
        for label, fn in (order if iteration % 2 == 0 else reversed(order)):
            viewer_preview.tessellate_brep_for_viewer = fn
            started = time.perf_counter(); response = client.get(f'/api/v1/projects/{project_id}/cad/candidates/{candidate_id}/preview?max_points=500'); paired_ms[label].append((time.perf_counter() - started) * 1000)
            response.raise_for_status()
            if response.json() != pc_cad: raise RuntimeError('Paired CAD API preview differs')
    viewer_preview.tessellate_brep_for_viewer = direct_tessellate
    from scan2cad_recovery import heatmap_generator, metrology_benchmark
    heatmap_code = inspect.getsource(heatmap_generator.HeatmapGenerator.generate_heatmap)
    begin = '        if n < 64:'; end = '        # 4. Optional PLY export'
    if heatmap_code.count(begin) != 1 or heatmap_code.count(end) != 1: raise RuntimeError('Installed heatmap color branch missing')
    prefix, tail = heatmap_code.split(begin, 1); _, suffix = tail.split(end, 1)
    old_color = ('        for i, val in enumerate(distances):\\n'
                 '            r, g, b = _scalar_to_rgb(float(val), v_min, v_max, tol=self.tolerance_band_mm)\\n'
                 '            colors[i, 0] = r\\n            colors[i, 1] = g\\n            colors[i, 2] = b\\n\\n')
    heatmap_code = prefix + old_color + end + suffix
    begin = '            for start in range(0, n, 4096):'; end = '            out_p.write_text('
    if heatmap_code.count(begin) != 1 or heatmap_code.count(end) != 1: raise RuntimeError('Installed heatmap export branch missing')
    prefix, tail = heatmap_code.split(begin, 1); _, suffix = tail.split(end, 1)
    old_rows = ('            for i in range(n):\\n'
                '                lines.append(f"{pts[i, 0]:.4f} {pts[i, 1]:.4f} {pts[i, 2]:.4f} "\\n'
                '                             f"{colors[i, 0]} {colors[i, 1]} {colors[i, 2]}")\\n')
    namespace = dict(vars(heatmap_generator)); exec(compile('if True:\\n' + prefix + old_rows + end + suffix, heatmap_generator.__file__, 'exec'), namespace)
    original_heatmap = heatmap_generator.HeatmapGenerator.generate_heatmap
    original_distance = metrology_benchmark.compute_point_to_mesh_distance
    batch_calls = []
    selected_batch = [8192]
    def observe_distance(points, mesh, batch_size):
        batch_calls.append((batch_size, selected_batch[0]))
        return original_distance(points, mesh, batch_size=selected_batch[0])
    metrology_benchmark.compute_point_to_mesh_distance = observe_distance
    heatmap_url = f'/api/v1/projects/{project_id}/metrology/heatmap.ply?candidate_id={candidate_id}'
    heatmap_generator.HeatmapGenerator.generate_heatmap = namespace['generate_heatmap']
    started = time.perf_counter(); old_heatmap = client.get(heatmap_url); old_heatmap_ms = (time.perf_counter() - started) * 1000; old_heatmap.raise_for_status()
    heatmap_generator.HeatmapGenerator.generate_heatmap = original_heatmap
    selected_batch[0] = 512
    started = time.perf_counter(); new_heatmap = client.get(heatmap_url); new_heatmap_ms = (time.perf_counter() - started) * 1000; new_heatmap.raise_for_status()
    metrology_benchmark.compute_point_to_mesh_distance = original_distance
    if batch_calls != [(512, 8192), (512, 512)]: raise RuntimeError(f'Installed mesh distance dispatch failed: {batch_calls}')
    if old_heatmap.content != new_heatmap.content or old_heatmap.headers['X-Heatmap-Summary'] != new_heatmap.headers['X-Heatmap-Summary']: raise RuntimeError('Installed HTTP heatmap parity failed')
    heatmap_summary = json.loads(new_heatmap.headers['X-Heatmap-Summary'])
    if heatmap_summary['candidate_id'] != candidate_id or heatmap_summary['point_count'] < 64: raise RuntimeError('Installed HTTP heatmap source or vector path missing')
    summary['heatmap'] = {'points': heatmap_summary['point_count'], 'ply_sha256': hashlib.sha256(new_heatmap.content).hexdigest(), 'parity': True, 'batch_calls': batch_calls, 'request_ms': [old_heatmap_ms, new_heatmap_ms]}
    revision = client.get(f'/api/v1/projects/{project_id}'); revision.raise_for_status()
    if revision.json()['revision'] != build.json()['revision']: raise RuntimeError('Installed CAD/Quest preview changed project')
    header = (b'ply\\nformat ascii 1.0\\nelement vertex 3\\nproperty float x\\nproperty float y\\nproperty float z\\n'
              b'element face 10000\\nproperty list uchar int vertex_indices\\nend_header\\n0 0 0\\n1 0 0\\n0 1 0\\n')
    rows = [b'3 0 1 2\\n'] * 10000
    rows[4096] = b'3 0 1 3\\n'
    invalid = header + b''.join(rows)
    invalid_reference = None
    for mode in ('fallback', 'rust'):
        rust_geometry._get_rust_lib = (lambda: None) if mode == 'fallback' else (lambda: lib)
        before = len(triangle_calls)
        project = client.post('/api/v1/projects', json={'name': 'Invalid ' + mode}); project.raise_for_status()
        project_id = project.json()['id']
        response = client.post(f'/api/v1/projects/{project_id}/upload?expected_revision=0&filename=invalid.ply', content=invalid, headers={'Content-Type': 'application/octet-stream'})
        outcome = (response.status_code, response.json())
        if response.status_code < 400 or (invalid_reference is not None and outcome != invalid_reference): raise RuntimeError('Invalid upload acceptance or error changed')
        recent = triangle_calls[before:]
        if (mode == 'fallback' and recent) or (mode == 'rust' and (not recent or recent[0] != 1 or 0 not in recent)): raise RuntimeError('Invalid PLY dispatch failed')
        raw = workspace / 'http-workspace' / 'project_files' / project_id / 'raw'
        if raw.exists() and any(raw.iterdir()): raise RuntimeError('Invalid upload was published')
        invalid_reference = outcome
    small_header = bytes([10]).join([b'ply', b'format binary_little_endian 1.0',
        b'element vertex 150', b'property float x', b'property float y', b'property float z', b'end_header', b''])
    small_payload = small_header + b''.join(struct.pack('<fff', float(i), 0.0, 1.0) for i in range(150))
    small_project = client.post('/api/v1/projects', json={'name':'Small identity'}); small_project.raise_for_status()
    small_id = small_project.json()['id']
    small_upload = client.post(f'/api/v1/projects/{small_id}/upload?expected_revision=0&filename=small.ply',
                               content=small_payload, headers={'Content-Type':'application/octet-stream'})
    small_upload.raise_for_status()
    small_asset = small_upload.json()['asset_id']
    small_response = client.get(f'/api/v1/projects/{small_id}/assets/{small_asset}/preview?max_points=200')
    small_response.raise_for_status(); small = small_response.json()
    if small.get('sampling_method') != 'IDENTITY_WITHIN_BUDGET' or small.get('display_points') != [[float(i),0.0,1.0] for i in range(150)]:
        raise RuntimeError('Installed small HTTP preview mismatch')
    if small.get('source_sha256') != hashlib.sha256(small_payload).hexdigest(): raise RuntimeError('Installed small source hash mismatch')
print(json.dumps({'module': rust_geometry.__file__, 'native_calls': summary, 'source_sha256': hashlib.sha256(payload).hexdigest(), 'point_sha256': reference[0], 'parity': True, 'invalid_status': invalid_reference[0], 'studio_assets': len(set(assets.paths)), 'quest_preview_sha256': quest_reference, 'quest_points': overlay['point_count'], 'quest_mesh_vertices': model['vertex_count'], 'quest_mesh_triangles': model['triangle_count'], 'quest_metrics': quest_metrics, 'quest_cad_triangles': quest_cad['triangle_count'], 'quest_cad_bindings': len(quest_cad['display_face_bindings']), 'quest_cad_parity': True, 'small_http_points':len(small['display_points']), 'small_http_method':small['sampling_method'], 'cad_request_ms': {'pc': pc_cad_ms, 'quest': quest_cad_ms}, 'cad_stages_ms': cad_stage_snapshot, 'cad_paired_ms': paired_ms, 'cad_paired_median_ms': {key: statistics.median(values) for key, values in paired_ms.items()}}))
"""
    browser_code = """
import hashlib, json, os, socket, sys, threading, time
from pathlib import Path
import cadquery as cq
import torch, trimesh
import uvicorn
from playwright.sync_api import sync_playwright
from scan2cad_recovery import rust_geometry
from scan2cad_recovery.api import create_app
workspace, executable = Path(sys.argv[1]), sys.argv[2]
if os.environ.get('CUDA_VISIBLE_DEVICES') != '-1' or torch.cuda.is_available(): raise RuntimeError('Browser reconstruction must be CPU-only')
app = create_app(workspace / 'browser-workspace', token='T' * 48)
lib = rust_geometry._get_rust_lib()
triangle = getattr(lib, 's2c_rust_validate_ascii_ply_triangles', None) if lib else None
vertex = getattr(lib, 's2c_rust_validate_ascii_ply_vertices', None) if lib else None
if triangle is None or vertex is None: raise RuntimeError('Installed PLY exports unavailable')
triangle_calls, vertex_calls = [], []
def observed_triangle(*args):
    value = triangle(*args); triangle_calls.append(value); return value
def observed_vertex(*args):
    value = vertex(*args); vertex_calls.append(value); return value
lib.s2c_rust_validate_ascii_ply_triangles = observed_triangle
lib.s2c_rust_validate_ascii_ply_vertices = observed_vertex
sock = socket.socket(); sock.bind(('127.0.0.1', 0)); sock.listen(128)
port = sock.getsockname()[1]
server = uvicorn.Server(uvicorn.Config(app, log_level='error', access_log=False))
thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True); thread.start()
try:
    deadline = time.monotonic() + 15
    while not server.started and thread.is_alive() and time.monotonic() < deadline: time.sleep(0.05)
    if not server.started: raise RuntimeError('Loopback server failed to start')
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=executable, headless=True, args=['--disable-gpu', '--enable-unsafe-swiftshader', '--use-gl=angle', '--use-angle=swiftshader'])
        try:
            page = browser.new_page(viewport={'width': 1366, 'height': 768})
            page.set_default_timeout(30000)
            errors = []
            previews = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('response', lambda response: previews.append(response) if '/assets/' in response.url and '/preview?' in response.url else None)
            page.goto(f'http://127.0.0.1:{port}/studio/', wait_until='domcontentloaded')
            page.locator('#projects-overview-name').fill('Installed PLY GUI')
            page.locator('#projects-overview-create button[type="submit"]').click()
            page.locator('#editor-panel').wait_for(state='visible')
            with page.expect_response(lambda response: '/upload?' in response.url and response.request.method == 'POST', timeout=30000) as upload:
                page.locator('#wizard-file-input').set_input_files(str(workspace / 'bunny.ply'))
            if upload.value.status != 201: raise RuntimeError(f'Browser upload failed: {upload.value.status}')
            page.locator('#wizard-step-2').wait_for(state='visible')
            if not previews or previews[-1].status != 200: raise RuntimeError(f'Browser preview failed: {[response.status for response in previews]}')
            preview = previews[-1].json()
            if preview.get('status') != 'PREVIEW_ONLY' or preview.get('display_point_count', 0) <= 0: raise RuntimeError('Preview did not contain scan points')
            page.wait_for_function('() => window.scan2cadViewer && window.scan2cadViewer.displayedCount > 0')
            displayed = page.evaluate('() => window.scan2cadViewer.displayedCount')
            if displayed != preview['display_point_count']: raise RuntimeError('Viewer point count differs from preview')
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            page.locator('#wizard-prepare-btn').click()
            page.locator('#wizard-step-3').wait_for(state='visible')
            if not triangle_calls or not all(triangle_calls) or not vertex_calls or not all(vertex_calls): raise RuntimeError('Browser upload did not use both native validators')
            build_result = None
            if sys.argv[3] == 'build':
                surface = trimesh.creation.icosphere(subdivisions=2)
                surface.update_faces(surface.triangles_center[:, 2] < 0.5)
                surface.remove_unreferenced_vertices()
                surface_path = workspace / 'open-surface.ply'; surface.export(surface_path)
                page.locator('#studio-primary-nav a[data-view="projects"]').click()
                page.locator('#projects-overview-name').fill('Installed open surface')
                page.locator('#projects-overview-create button[type="submit"]').click()
                page.locator('#editor-panel').wait_for(state='visible')
                page.locator('#wizard-file-input').set_input_files(str(surface_path))
                page.locator('#wizard-step-2').wait_for(state='visible')
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                page.locator('#wizard-prepare-btn').click()
                page.locator('#wizard-step-3').wait_for(state='visible')
                page.locator('#wizard-run-btn').click()
                page.locator('#wizard-step-4:not([hidden]), #workflow-feedback[data-kind="error"]').first.wait_for(state='visible', timeout=90000)
                if not page.locator('#wizard-step-4').is_visible(): raise RuntimeError(f"Open-surface build failed: {page.locator('#workflow-feedback').inner_text()}")
                title = page.locator('#wizard-success-title').inner_text()
                if not title.startswith('Open surface') or not page.locator('#wizard-open-surface-help').is_visible() or not page.locator('#candidate-confirm').is_hidden(): raise RuntimeError('Open surface status was not preserved')
                with page.expect_download(timeout=30000) as download:
                    page.locator('#wizard-downloads-grid button.is-primary').click()
                exported = workspace / 'open-surface.step'; download.value.save_as(exported)
                data = exported.read_bytes()
                if len(data) <= 100 or b'ISO-10303-21' not in data[:1024]: raise RuntimeError('STEP download is invalid')
                shape = cq.importers.importStep(str(exported)).val()
                face_count, solid_count = len(shape.Faces()), len(shape.Solids())
                if face_count < 1 or solid_count != 0: raise RuntimeError('Downloaded STEP does not preserve open-surface topology')
                build_result = {'kind': 'open_surface', 'status': title, 'step_bytes': len(data), 'step_sha256': hashlib.sha256(data).hexdigest(), 'faces': face_count, 'solids': solid_count, 'cuda_hidden': True}
            if sys.argv[3] == 'closed':
                first = trimesh.creation.box(extents=(4,4,4))
                second = trimesh.creation.box(extents=(3,3,3)); second.apply_translation((8,0,0))
                closed_path = workspace / 'closed-solids.stl'; trimesh.util.concatenate((first, second)).export(closed_path)
                page.locator('#studio-primary-nav a[data-view="projects"]').click()
                page.locator('#projects-overview-name').fill('Installed two closed solids')
                page.locator('#projects-overview-create button[type="submit"]').click()
                page.locator('#editor-panel').wait_for(state='visible')
                page.locator('#wizard-file-input').set_input_files(str(closed_path))
                page.locator('#wizard-step-2').wait_for(state='visible')
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                page.locator('#wizard-prepare-btn').click()
                page.locator('#wizard-step-3').wait_for(state='visible')
                page.locator('#wizard-run-btn').click()
                page.locator('#wizard-step-4:not([hidden]), #workflow-feedback[data-kind="error"]').first.wait_for(state='visible', timeout=90000)
                if not page.locator('#wizard-step-4').is_visible(): raise RuntimeError(f"Closed-solid build failed: {page.locator('#workflow-feedback').inner_text()}")
                title = page.locator('#wizard-success-title').inner_text()
                if title.startswith('Open surface'): raise RuntimeError('Closed input was reported as open')
                with page.expect_download(timeout=30000) as download:
                    page.locator('#wizard-downloads-grid button.is-primary').click()
                exported = workspace / 'closed-solids.step'; download.value.save_as(exported)
                data = exported.read_bytes()
                if len(data) <= 100 or b'ISO-10303-21' not in data[:1024]: raise RuntimeError('STEP download is invalid')
                shape = cq.importers.importStep(str(exported)).val()
                solids = shape.Solids(); volumes = sorted(float(solid.Volume()) for solid in solids)
                if not shape.isValid() or len(solids) != 2 or any(abs(actual - expected) > 1e-5 for actual, expected in zip(volumes, (27.0,64.0))): raise RuntimeError(f'Closed-solid geometry changed: {volumes}')
                build_result = {'kind': 'closed_solids', 'status': title, 'step_bytes': len(data), 'step_sha256': hashlib.sha256(data).hexdigest(), 'faces': len(shape.Faces()), 'solids': len(solids), 'volumes_mm3': volumes, 'cuda_hidden': True}
            if errors: raise RuntimeError(f'Browser JavaScript errors: {errors}')
            print(json.dumps({'module': rust_geometry.__file__, 'upload_status': upload.value.status, 'triangle_calls': len(triangle_calls), 'vertex_calls': len(vertex_calls), 'project_created': True, 'preview_status': previews[-1].status, 'displayed_points': displayed, 'scale_step_completed': True, 'reconstruction': build_result, 'page_errors': errors}))
        finally:
            browser.close()
finally:
    server.should_exit = True; thread.join(timeout=10); sock.close()
    if thread.is_alive(): raise RuntimeError('Loopback server did not stop')
"""
    topology_code = """
import json
import inspect
import cadquery as cq
import numpy as np
from scan2cad_recovery import smart_cad_engine, viewer_preview
vertices = np.array([[0,0,0],[1,0,0],[0,1,0],[3,0,0],[4,0,0],[3,1,0]], dtype=float)
result = smart_cad_engine.mesh_surface_topology(vertices, np.array([[0,1,2],[3,4,5]]))
if (result['boundary_edges'], result['component_count'], result['closed_component_count'], result['can_form_solid']) != (6,2,0,False): raise RuntimeError('Installed open topology result changed')
try:
    smart_cad_engine.mesh_surface_topology(vertices[:3], np.repeat([[0,1,3]], 3, axis=0))
except IndexError:
    pass
else:
    raise RuntimeError('Installed topology accepted invalid index')
shape = cq.Workplane('XY').box(20, 20, 2).faces('>Z').workplane().hole(2).val()
hole_index = next(i for i, face in enumerate(shape.Faces()) if face.geomType() == 'CYLINDER')
bindings = [{'face_index': hole_index, 'feature_id': 'holes', 'parameter_key': 'hole_diameter', 'surface_type': 'CYLINDER'}]
vertices, faces, triangle_bindings = viewer_preview.tessellate_brep_for_viewer(shape, bindings)
code = inspect.getsource(viewer_preview.sample_mesh_for_viewer)
vector = '        weights = sampling_p[np.searchsorted(valid_faces, remaining)]'
scalar = '        weights = np.asarray(\\n            [sampling_p[np.searchsorted(valid_faces, index)] for index in remaining]\\n        )'
if code.count(vector) != 1: raise RuntimeError('Installed vectorized preview not present')
namespace = dict(vars(viewer_preview)); exec(compile(code.replace(vector, scalar), viewer_preview.__file__, 'exec'), namespace)
kwargs = dict(seed=17, max_display_faces=len(faces), max_display_points=50, face_bindings=triangle_bindings)
old = namespace['sample_mesh_for_viewer'](vertices, faces, **kwargs)
new = viewer_preview.sample_mesh_for_viewer(vertices, faces, **kwargs)
if json.dumps(old, separators=(',', ':')) != json.dumps(new, separators=(',', ':')): raise RuntimeError('Installed CAD feature preview changed')
if not any(binding and binding['feature_id'] == 'holes' for binding in new['display_face_bindings']): raise RuntimeError('Installed preview lost CAD feature binding')
import OCP.BRep
class OversizedMesh:
    def NbTriangles(self): return 250001
    def NbNodes(self): raise AssertionError('oversized vertices copied')
class FakeTool:
    @staticmethod
    def Triangulation_s(*args): return OversizedMesh()
original_tool = OCP.BRep.BRep_Tool
try:
    OCP.BRep.BRep_Tool = FakeTool
    try: viewer_preview.tessellate_brep_for_viewer(shape, [])
    except ValueError as exc:
        if str(exc) != 'VIEWER_BREP_TRIANGLE_LIMIT': raise
    else: raise RuntimeError('Installed preview accepted oversized face')
finally: OCP.BRep.BRep_Tool = original_tool
import trimesh
from scan2cad_recovery.reconstruction import geometric_evidence
code = inspect.getsource(geometric_evidence._detect_mesh_transition_evidence)
start = '    if len(flat_labels) < 4096:\\n'; end = '        weights = areas[face_indices]\\n'
before, tail = code.split(start, 1); _, after = tail.split(end, 1)
scalar = '    for label in np.unique(flat_labels):\\n        face_indices = np.flatnonzero(flat_labels == label)\\n        if len(face_indices) < 2:\\n            continue\\n        cached = None\\n'
code = before + scalar + end + after
before, tail = code.split('    if len(face_adjacency) >= 10_000:\\n', 1)
end = '    _, labels = connected_face_components(len(strict_supports), patch_pairs)\\n'; _, after = tail.split(end, 1)
scalar_pairs = '''    patch_pairs = set()
    for (left_face, right_face), angle in zip(face_adjacency, face_angles):
        left_patch = face_to_support.get(int(left_face))
        right_patch = face_to_support.get(int(right_face))
        if left_patch is None or right_patch is None or left_patch == right_patch:
            continue
        if 1.0 <= angle <= 35.0:
            patch_pairs.add(tuple(sorted((left_patch, right_patch))))
    if not patch_pairs:
        return [], []
    patch_pairs = np.asarray(sorted(patch_pairs), dtype=np.int64)
'''
code = before + scalar_pairs + end + after
replacements = {
    '_weighted_transition_average(canonical_normals[face_indices], weights)': 'np.average(canonical_normals[face_indices], axis=0, weights=weights)',
    '_weighted_transition_average(centroids[face_indices], weights)': 'np.average(centroids[face_indices], axis=0, weights=weights)',
    '_weighted_transition_average(\\n                normals[face_indices] * orientation_sign, weights\\n            )': 'np.average(\\n                normals[face_indices] * orientation_sign, axis=0, weights=weights\\n            )',
}
for optimized, baseline in replacements.items():
    if code.count(optimized) != 1: raise RuntimeError('Installed weighted average source changed')
    code = code.replace(optimized, baseline)
before, tail = code.split('    contact_index = None\\n', 1)
loop = '    for candidate in candidates.values():\\n'; _, after = tail.split(loop, 1)
code = before + loop + after
before, tail = code.split('        contacts = None\\n', 1); end = '        supports = []\\n'; _, after = tail.split(end, 1)
scalar_contacts = '''        contacts = {}
        for left_face, right_face in face_adjacency:
            left_face, right_face = int(left_face), int(right_face)
            if left_face in transition_faces and right_face in face_to_support:
                support_index = face_to_support[right_face]
            elif right_face in transition_faces and left_face in face_to_support:
                support_index = face_to_support[left_face]
            else:
                continue
            contacts[support_index] = contacts.get(support_index, 0) + 1
'''
code = before + scalar_contacts + end + after
namespace = dict(vars(geometric_evidence)); exec(compile(code, geometric_evidence.__file__, 'exec'), namespace)
cylinder = trimesh.creation.cylinder(radius=5, height=10, sections=128)
mesh = trimesh.util.concatenate([cylinder.copy().apply_translation((i * 20, 0, 0)) for i in range(16)])
if len(mesh.face_adjacency) < 10000: raise RuntimeError('Transition fixture too small')
args = (np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(mesh.area_faces), np.asarray(mesh.face_adjacency), np.asarray(mesh.face_normals), 1.0, 0.1)
calls = []; original_pairs = geometric_evidence._transition_patch_pairs
def observe_pairs(*args): calls.append(1); return original_pairs(*args)
geometric_evidence._transition_patch_pairs = observe_pairs
average_calls = []; original_average = geometric_evidence._weighted_transition_average
def observe_average(*args): average_calls.append(1); return original_average(*args)
geometric_evidence._weighted_transition_average = observe_average
native_weighted_calls = []; original_weighted = geometric_evidence.weighted_face_pairs_rust
def observe_weighted(*args):
    result = original_weighted(*args)
    native_weighted_calls.append(None if result is None else len(result))
    return result
geometric_evidence.weighted_face_pairs_rust = observe_weighted
contact_calls = []; original_contacts = geometric_evidence._indexed_transition_contacts
def observe_contacts(*args): contact_calls.append(1); return original_contacts(*args)
geometric_evidence._indexed_transition_contacts = observe_contacts
old = namespace['_detect_mesh_transition_evidence'](*args); new = geometric_evidence._detect_mesh_transition_evidence(*args)
if len(calls) != 1: raise RuntimeError('Installed vectorized pair path not exercised')
if not native_weighted_calls or any(count is None for count in native_weighted_calls): raise RuntimeError('Installed native weighted path not exercised')
encode = lambda value: json.dumps(value, sort_keys=True, default=lambda obj: obj.tolist())
if encode(old) != encode(new): raise RuntimeError('Installed transition detection differs')
import sys
with np.load(sys.argv[1], allow_pickle=False) as fixture:
    rounded = trimesh.Trimesh(vertices=fixture['vertices'], faces=fixture['faces'], process=False)
rounded_args = (np.asarray(rounded.vertices), np.asarray(rounded.faces), np.asarray(rounded.area_faces), np.asarray(rounded.face_adjacency), np.asarray(rounded.face_normals), 1.0, 0.1)
old = namespace['_detect_mesh_transition_evidence'](*rounded_args); new = geometric_evidence._detect_mesh_transition_evidence(*rounded_args)
if encode(old) != encode(new) or len(new[0]) != 65: raise RuntimeError('Installed rounded transition parity failed')
if not contact_calls: raise RuntimeError('Installed contact index path not exercised')
from scan2cad_recovery import mesh_components
count = 2500; base = np.arange(count, dtype=np.int64)[:, None] * 4
signature_faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
signature_labels = np.tile(np.arange(count, dtype=np.uint64) + np.uint64(2**63), 2)
batch_calls = []; old_batch = mesh_components._component_euler_batched
def observe_batch(*args): batch_calls.append(1); return old_batch(*args)
mesh_components._component_euler_batched = observe_batch
euler_native_calls = []; old_euler_native = mesh_components.rust_geometry.component_euler_rust
def observe_euler_native(*args):
    result = old_euler_native(*args)
    euler_native_calls.append(None if result is None else len(args[0]))
    return result
mesh_components.rust_geometry.component_euler_rust = observe_euler_native
boundary_native_calls = []; old_boundary_native = mesh_components.rust_geometry.boundary_components_rust
def observe_boundary_native(*args):
    result = old_boundary_native(*args)
    boundary_native_calls.append(None if result is None else len(args[0]))
    return result
mesh_components.rust_geometry.boundary_components_rust = observe_boundary_native
full_boundary_calls = []; old_full_boundary = mesh_components.rust_geometry.full_boundary_rust
def observe_full_boundary(*args):
    try: result = old_full_boundary(*args)
    except ValueError:
        full_boundary_calls.append('invalid'); raise
    full_boundary_calls.append(None if result is None else len(args[0]))
    return result
mesh_components.rust_geometry.full_boundary_rust = observe_full_boundary
search_calls = []; old_search = np.searchsorted
def observe_search(*args, **kwargs): search_calls.append(1); return old_search(*args, **kwargs)
np.searchsorted = observe_search
try:
    euler = mesh_components.component_euler_signature(signature_faces, signature_labels)
    boundary = mesh_components.component_boundary_signature(signature_faces, signature_labels)
    mesh_components.rust_geometry.full_boundary_rust = lambda *_: None
    boundary_fallback = mesh_components.component_boundary_signature(signature_faces, signature_labels)
    mesh_components.rust_geometry.full_boundary_rust = observe_full_boundary
finally: np.searchsorted = old_search
if euler != (1,) * count or boundary != (1,) * count or boundary_fallback != boundary or not euler_native_calls or any(value is None for value in euler_native_calls) or not full_boundary_calls or any(value is None for value in full_boundary_calls) or not search_calls or not boundary_native_calls or any(value is None for value in boundary_native_calls): raise RuntimeError('Installed signature parity or optimized path failed')
bad_faces = signature_faces.copy(); bad_faces[1] = bad_faces[0]
try: mesh_components.component_boundary_signature(bad_faces, signature_labels)
except ValueError as exc:
    if str(exc) != 'INVALID_COMPONENT_BOUNDARY_SIGNATURE': raise
else: raise RuntimeError('Installed full native signature accepted split edge')
if 'invalid' not in full_boundary_calls: raise RuntimeError('Installed full native split-edge check not exercised')
try: mesh_components.component_boundary_signature(np.array([[0, 1, 2], [1, 3, 2]]), np.array([2**63 + 1, 2**63 + 2], dtype=np.uint64))
except ValueError as exc:
    if str(exc) != 'INVALID_COMPONENT_BOUNDARY_SIGNATURE': raise
else: raise RuntimeError('Installed signature accepted split edge')
from scan2cad_recovery.multiscan_workflow import _balanced_multiscan_points
source = np.column_stack((np.arange(20, dtype=float), np.zeros((20, 2))))
sampled, sample_meta = _balanced_multiscan_points([{'points': source}] * 7, [np.eye(4)] * 7, max_points=10)
if len(sampled) != 10 or sum(sample_meta['sampled_point_counts']) != 10: raise RuntimeError('Installed multiscan point limit failed')
print(json.dumps({'module': smart_cad_engine.__file__, 'viewer_module': viewer_preview.__file__, 'transition_module': geometric_evidence.__file__, 'signatures_module': mesh_components.__file__, 'signature_components': count, 'euler_batch_calls': len(batch_calls), 'euler_native_faces': euler_native_calls, 'boundary_search_calls': len(search_calls), 'boundary_native_edges': boundary_native_calls, 'full_boundary_calls': full_boundary_calls, 'large_unsigned_boundary_parity': True, 'split_edge_rejected': True, 'transition_faces': len(mesh.faces), 'transition_adjacencies': len(mesh.face_adjacency), 'transition_pair_calls': len(calls), 'transition_average_calls': len(average_calls), 'transition_native_weighted_groups': native_weighted_calls, 'transition_parity': True, 'rounded_fillets': len(new[0]), 'contact_index_calls': len(contact_calls), 'open_components': 2, 'invalid_index_rejected': True, 'cad_faces': len(faces), 'cad_binding_parity': True, 'early_face_limit': True}))
"""
    with tempfile.TemporaryDirectory(prefix="scan2cad-installed-candidate-") as temp_dir:
        temp_path = Path(temp_dir)
        environment = temp_path / "venv"
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(environment)],
            check=True,
        )
        python = environment / "Scripts/python.exe"
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--offline",
                "--no-cache",
                "--python",
                str(python),
                "--no-deps",
                str(wheel),
            ],
            check=True,
        )
        dependency_path = sysconfig.get_paths()["purelib"]
        (environment / "Lib/site-packages/codex-dependencies.pth").write_text(
            f"import os,sys; os.environ['CUDA_VISIBLE_DEVICES']='-1'; sys.path.append({ascii(dependency_path)})\n",
            encoding="ascii",
        )
        workspace = temp_path / "workspace"
        workspace.mkdir()
        shutil.copy2(root / "fixtures/real_scans/bunny.ply", workspace / "bunny.ply")
        shutil.copy2(root / "fixtures/real_scans/cycloidal.ply", workspace / "cycloidal.ply")
        shutil.copy2(root / "fixtures/synthetic_four_hole_plate.ply", workspace / "plate.ply")
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
        import numpy as np
        import trimesh

        sys.path.insert(0, str(root / "tests"))
        from test_general_primitive_evidence import _extruded_rounded_profile  # type: ignore[import-not-found]  # tests/ was added to sys.path above

        part = _extruded_rounded_profile(groove=False)
        rounded = trimesh.util.concatenate([part.copy().apply_translation((i * 100, 0, 0)) for i in range(65)])
        if not isinstance(rounded, trimesh.Trimesh):
            raise TypeError("Primitive evidence fixture did not produce a triangle mesh")
        np.savez(workspace / "transition.npz", vertices=rounded.vertices, faces=rounded.faces)
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        reference = None
        mesh_reference = None
        summary = {}
        for mode in ("fallback", "rust"):
            run = subprocess.run(
                [str(python), "-c", code, mode, str(workspace)],
                cwd=temp_path,
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            if run.returncode:
                raise RuntimeError(
                    f"Installed preview probe failed: {run.stderr[-3000:]}"
                )
            observed = json.loads(run.stdout.splitlines()[-1])
            metadata = observed["metadata"]
            module = Path(observed["module"]).resolve()
            native_dll = Path(observed["dll"]).resolve()
            if not module.is_relative_to(environment) or not native_dll.is_relative_to(
                environment
            ):
                raise RuntimeError(
                    "Module or DLL did not load from isolated installation"
                )
            if metadata.get("source_dirty") is not True or hashlib.sha256(
                native_dll.read_bytes()
            ).hexdigest() != metadata.get("geometry_core_sha256"):
                raise RuntimeError("Installed identity does not match candidate DLL")
            calls = [
                observed[key]
                for key in ("triangle_calls", "vertex_calls", "metadata_calls")
            ]
            if (
                observed["status"] != 0
                or observed["counts"] != [35947, 69451]
                or (mode == "fallback" and any(calls))
                or (
                    mode == "rust"
                    and any(not group or not all(group) for group in calls)
                )
            ):
                raise RuntimeError(f"Installed dispatch failed: {observed}")
            output = json.loads(
                (workspace / f"{mode}.json").read_text(encoding="utf-8")
            )
            if reference is not None and output != reference:
                raise RuntimeError("Installed preview parity failed")
            reference = output
            if mesh_reference is not None and observed["mesh_hash"] != mesh_reference:
                raise RuntimeError("Installed mesh preview parity failed")
            mesh_reference = observed["mesh_hash"]
            summary[mode] = {
                "native_calls": [len(group) for group in calls],
                "capture_calls": observed["capture_calls"],
                "extract_calls": len(observed["extract_calls"]),
                "mesh_hash": observed["mesh_hash"],
                "metadata": metadata,
            }
        http_run = subprocess.run(
            [str(python), "-c", http_code, str(workspace)],
            cwd=temp_path,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
        if http_run.returncode:
            raise RuntimeError(
                f"Installed HTTP probe failed: {http_run.stderr[-3000:]}"
            )
        http_result = json.loads(http_run.stdout.splitlines()[-1])
        if not Path(http_result["module"]).resolve().is_relative_to(environment):
            raise RuntimeError("HTTP module did not load from isolated installation")
        topology_run = subprocess.run(
            [str(python), "-c", topology_code, str(workspace / "transition.npz")],
            cwd=temp_path,
            env={**env, "CUDA_VISIBLE_DEVICES": "-1"},
            check=False,
            capture_output=True,
            text=True,
        )
        if topology_run.returncode:
            raise RuntimeError(
                f"Installed topology probe failed: {topology_run.stderr[-3000:]}"
            )
        topology_result = json.loads(topology_run.stdout.splitlines()[-1])
        if not Path(topology_result["module"]).resolve().is_relative_to(environment):
            raise RuntimeError(
                "Topology module did not load from isolated installation"
            )
        if not Path(topology_result["viewer_module"]).resolve().is_relative_to(environment):
            raise RuntimeError("CAD preview did not load from isolated installation")
        if not Path(topology_result["transition_module"]).resolve().is_relative_to(environment):
            raise RuntimeError("Transition detection did not load from isolated installation")
        if not Path(topology_result["signatures_module"]).resolve().is_relative_to(environment):
            raise RuntimeError("Topology signatures did not load from isolated installation")
        browser_result = None
        if args.browser_executable:
            browser_run = subprocess.run(
                [
                    str(python),
                    "-c",
                    browser_code,
                    str(workspace),
                    str(args.browser_executable.resolve(strict=True)),
                    "build"
                    if args.browser_build
                    else "closed"
                    if args.browser_closed_build
                    else "preview",
                ],
                cwd=temp_path,
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            if browser_run.returncode:
                raise RuntimeError(
                    f"Installed browser probe failed: {browser_run.stderr[-3000:]}"
                )
            browser_result = json.loads(browser_run.stdout.splitlines()[-1])
            if not Path(browser_result["module"]).resolve().is_relative_to(environment):
                raise RuntimeError(
                    "Browser backend did not load from isolated installation"
                )
        print(
            json.dumps(
                {
                    "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
                    "modes": summary,
                    "exact_preview_parity": True,
                    "http_upload": http_result,
                    "topology": topology_result,
                    "browser": browser_result,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
