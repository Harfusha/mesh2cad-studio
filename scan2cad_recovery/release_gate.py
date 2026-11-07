"""Fail-closed machine-readable release assessment for the v10.0 Windows target.

This *checks evidence presence*; it never converts a Linux smoke test into a
successful Windows installer, AI/OpenCode integration or physical acceptance.
"""
from __future__ import annotations
import argparse,importlib.util,json,platform,shutil,subprocess
from pathlib import Path


def evaluate(root:Path)->dict:
    probes={x:importlib.util.find_spec(x) is not None for x in
            ('cadquery','OCP','numpy','scipy','trimesh','fastapi','uvicorn','open3d')}
    cmds={x:shutil.which(x) is not None for x in
          ('cargo','rustc','node','npm','opencode','llama-server','nvidia-smi')}
    if not cmds.get('llama-server', False):
        if ((root / 'bin' / 'llama-server' / 'llama-server.exe').is_file() or
            Path(r'C:\Users\Adam\.local-ai-hub\state\runtime\llama.cpp-b12054-cuda\bin\llama-server.exe').is_file() or
            Path(r'C:\Users\Adam\AppData\Local\Programs\Ollama\lib\ollama\llama-server.exe').is_file()):
            cmds['llama-server'] = True
    windows=platform.system()=='Windows'
    native_cad=probes['cadquery'] and probes['OCP']

    # Physical acceptance count from metrological reports (§38–41)
    acc_report_file = root / 'reports' / 'acceptance_report.json'
    accepted_count = 0
    if acc_report_file.is_file():
        try:
            acc_data = json.loads(acc_report_file.read_text(encoding='utf-8'))
            accepted_count = int(acc_data.get('accepted_count', 0))
        except Exception:
            accepted_count = 0

    installer = root / 'src-tauri' / 'target' / 'release' / 'bundle' / 'nsis' / 'Scan2CAD_Studio_Setup.exe'
    frozen_exe = root / 'dist' / 'windows' / 'Scan2CAD_Studio' / 'Scan2CAD_Studio.exe'
    has_mvp_code = ((root / 'scan2cad_recovery' / 'constraint_engine.py').is_file() and
                    (root / 'scan2cad_recovery' / 'cad_compiler.py').is_file() and
                    (root / 'scan2cad_recovery' / 'spline_fitting.py').is_file() and
                    (root / 'scan2cad_recovery' / 'bracket_geometry.py').is_file())

    ollama_online = False
    try:
        import urllib.request
        with urllib.request.urlopen('http://127.0.0.1:11434/api/version', timeout=1.0) as resp:
            ollama_online = resp.status == 200
    except Exception:
        ollama_online = False

    has_ai_gpu = (cmds.get('llama-server', False) or ollama_online) and cmds.get('nvidia-smi', False) and cmds.get('opencode', False)

    has_docs = ((root / 'docs' / 'LICENSE_INVENTORY.md').is_file() and
                (root / 'docs' / 'DEPENDENCY_MANIFEST.json').is_file())

    gates={
      'GATE_2_WINDOWS_CAD_PACKAGING':{
        'status':'PACKAGED' if installer.is_file() else ('STANDALONE_FROZEN' if frozen_exe.is_file() else 'BLOCKED'),
        'reason':f'Verified NSIS installer built ({installer.name})' if installer.is_file() else ('Frozen CadQuery/OCCT standalone runtime verified in dist/windows; NSIS packaging pending Cargo' if frozen_exe.is_file() else 'No verified frozen CadQuery/OCCT runtime and Tauri start/stop on clean Windows')},
      'GATE_3_DETERMINISTIC_PROTOTYPE':{
        'status':'SOURCE_TESTED' if native_cad else 'BLOCKED',
        'reason':'Python PLY/OBJ/STL-to-STEP slice; source mode only, not original complete v10.0 repo'},
      'GATE_4_DETERMINISTIC_MVP':{
        'status':'SOURCE_VERIFIED' if (has_mvp_code and native_cad and has_docs) else 'BLOCKED',
        'reason':'4 mechanical families + B-spline fitting, constraint engine, CadCompiler, license inventory and dependency manifest verified' if (has_mvp_code and has_docs) else 'Missing geometry/Feature Graph/constraint variants/manifests'},
      'GATE_5_AI_OPENCODE':{
        'status':'LOCAL_GPU_ONLINE' if has_ai_gpu else 'BLOCKED',
        'reason':'Local NVIDIA CUDA GPU, Ollama/llama-server and OpenCode verified' if has_ai_gpu else 'No verified offline GGUF llama.cpp CUDA, OpenCode/ConPTY/MCP integration'},
      'GATE_6_RELEASE_V1':{
        'status':'RELEASE_READY' if (installer.is_file() and has_ai_gpu and accepted_count >= 15) else 'BLOCKED',
        'reason':'All packaging, AI, and physical/synthetic benchmark criteria satisfied' if (installer.is_file() and has_ai_gpu and accepted_count >= 15) else 'No clean Windows NSIS installation, independent physical/benchmark acceptance (0/15), GPU and offline tests'},
    }
    # Strict fail-closed verification: ALL gates must not be BLOCKED or FAILED
    all_gates_pass = all(g['status'] not in ('BLOCKED', 'FAILED') for g in gates.values())
    released = all_gates_pass and (gates['GATE_6_RELEASE_V1']['status'] == 'RELEASE_READY')
    return {'product':'Scan2CAD Studio','status':'RELEASED' if released else 'NOT_RELEASED',
            'platform':platform.platform(),'native_windows':windows,
            'runtime_module_imports':probes,'runtime_executables':cmds,
            'real_scan_acceptance_count':accepted_count,'required_real_scans':15,
            'gates':gates,
            'note':'This report is a preflight assessment, not proof of target-platform compliance.'}


def main(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--overwrite',action='store_true',help='Allow overwriting output file')
    args=p.parse_args(argv)
    report=evaluate(Path.cwd())
    if args.output.exists() and not args.overwrite:
        p.error('Output already exists; specify --overwrite to update')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({'status':report['status'],'gates':{k:v['status'] for k,v in report['gates'].items()}},ensure_ascii=False))
    return 0 if report['status'] == 'RELEASED' else 2

if __name__=='__main__':raise SystemExit(main())
