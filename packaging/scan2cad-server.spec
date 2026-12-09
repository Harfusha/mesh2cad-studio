# ruff: noqa: F821
# PyInstaller injects SPECPATH, Analysis, PYZ, and EXE into spec globals.
# -*- mode: python ; coding: utf-8 -*-
import hashlib
import json
import os
import sys

repo_root = os.path.abspath(os.path.join(SPECPATH, os.pardir))
web_dir = os.path.join(repo_root, 'web')
datas = [(web_dir, 'web')]
build_metadata = os.environ.get('SCAN2CAD_BUILD_METADATA_PATH')
if build_metadata and os.path.isfile(build_metadata):
    datas.append((build_metadata, '.'))
geometry_override = os.environ.get('SCAN2CAD_BUILD_GEOMETRY_DLL')
geometry_core = geometry_override or os.path.join(repo_root, 'scan2cad_recovery', 'scan2cad_geometry_core.dll')
if not os.path.isfile(geometry_core):
    raise RuntimeError(f'Missing native geometry library: {geometry_core}')
if geometry_override:
    if os.path.basename(geometry_core) != 'scan2cad_geometry_core.dll' or not build_metadata:
        raise RuntimeError('The geometry build override requires the runtime DLL name and build metadata')
    with open(build_metadata, encoding='utf-8') as metadata_file:
        expected_hash = json.load(metadata_file)['geometry_core_sha256']
    with open(geometry_core, 'rb') as geometry_file:
        if not os.path.getsize(geometry_core) or hashlib.file_digest(geometry_file, 'sha256').hexdigest() != expected_hash:
            raise RuntimeError('Frozen geometry DLL does not match the build metadata')
if sys.platform == 'win32':
    import winpty

    winpty_dir = os.path.dirname(winpty.__file__)
    for runtime_file in ('conpty.dll', 'OpenConsole.exe'):
        runtime_path = os.path.join(winpty_dir, runtime_file)
        if not os.path.isfile(runtime_path):
            raise RuntimeError(f'Missing pywinpty runtime file: {runtime_path}')
        datas.append((runtime_path, 'winpty'))

a = Analysis(
    [os.path.join(repo_root, 'scripts', 'run_cli.py')],
    pathex=[repo_root],
    binaries=[(geometry_core, 'scan2cad_recovery')],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    noarchive=False,
    optimize=0,
)

# Keep torch_cuda.dll's direct CUDA dependencies; exclude unused cuDNN feature DLLs to fit NSIS.
# shortcut: CUDA code uses tensor operations only; include full cuDNN set if neural-network operations are added.
excluded_patterns = [
    'cudnn_adv64_9.dll',
    'cudnn_cnn64_9.dll',
    'cudnn_engines_precompiled64_9.dll',
    'cudnn_engines_runtime_compiled64_9.dll',
    'cudnn_graph64_9.dll',
    'cudnn_heuristic64_9.dll',
    'cudnn_ops64_9.dll',
    'cusolvermg',
]
a.binaries = [
    b for b in a.binaries
    if not any(pat in os.path.basename(b[0]).lower() for pat in excluded_patterns)
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='scan2cad-server',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

