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
    windows=platform.system()=='Windows'
    native_cad=probes['cadquery'] and probes['OCP']
    # Requirements of the master spec are not reducible to executable presence.
    # These must be independently documented on target hardware.
    gates={
      'GATE_2_WINDOWS_CAD_PACKAGING':{
        'status':'BLOCKED','reason':'No verified frozen CadQuery/OCCT runtime and Tauri start/stop on clean Windows'},
      'GATE_3_DETERMINISTIC_PROTOTYPE':{
        'status':'SOURCE_TESTED' if native_cad else 'BLOCKED',
        'reason':'Python PLY/OBJ/STL-to-STEP slice; source mode only, not original complete v10.0 repo'},
      'GATE_4_DETERMINISTIC_MVP':{
        'status':'BLOCKED','reason':'Missing broad geometry/Feature Graph/constraint variants/complete desktop GUI'},
      'GATE_5_AI_OPENCODE':{
        'status':'BLOCKED','reason':'No verified offline GGUF llama.cpp CUDA, OpenCode/ConPTY/MCP integration'},
      'GATE_6_RELEASE_V1':{
        'status':'BLOCKED','reason':'No clean Windows NSIS installation, independent physical-scans acceptance (0/15), GPU and offline tests'},
    }
    return {'product':'Scan2CAD Studio','status':'NOT_RELEASED',
            'platform':platform.platform(),'native_windows':windows,
            'runtime_module_imports':probes,'runtime_executables':cmds,
            'real_scan_acceptance_count':0,'required_real_scans':15,
            'gates':gates,
            'note':'This report is a preflight assessment, not proof of target-platform compliance.'}


def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(argv)
    report=evaluate(Path.cwd())
    if args.output.exists():p.error('Output already exists; no silent overwrite')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({'status':report['status'],'gates':{k:v['status'] for k,v in report['gates'].items()}},ensure_ascii=False))
    return 2

if __name__=='__main__':raise SystemExit(main())
