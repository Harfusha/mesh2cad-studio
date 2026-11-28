# ruff: noqa: F821
# PyInstaller injects SPECPATH, Analysis, PYZ, and EXE into spec globals.
# -*- mode: python ; coding: utf-8 -*-
import os
import sys

repo_root = os.path.abspath(os.path.join(SPECPATH, os.pardir))
web_dir = os.path.join(repo_root, 'web')
datas = [(web_dir, 'web')]
build_metadata = os.environ.get('SCAN2CAD_BUILD_METADATA_PATH')
if build_metadata and os.path.isfile(build_metadata):
    datas.append((build_metadata, '.'))
geometry_core = os.path.join(repo_root, 'scan2cad_recovery', 'scan2cad_geometry_core.dll')
if not os.path.isfile(geometry_core):
    raise RuntimeError(f'Missing native geometry library: {geometry_core}')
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
    excludes=['torch.distributions', 'torch.testing'],
    noarchive=False,
    optimize=0,
)

# Strip unused heavy libraries (>1 GB) that push the standalone binary over the NSIS 2GB limit:
# Scan2CAD only needs core PyTorch tensor operations, CUDA runtime, and SVD/PCA.
# It does NOT use deep neural networks (cuDNN), FFTs (cuFFT), or multi-GPU distributed solver (cusolverMg).
excluded_patterns = [
    'cufft',
    'cudnn',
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

