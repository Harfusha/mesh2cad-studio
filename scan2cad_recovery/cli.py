"""Explicit offline vertical slice: calibrated scan -> measured proposal -> native STEP.

The command is deliberately noninteractive and requires TWO explicit review
acknowledgments. It never guesses a scale or silently approves hole topology.
"""
from __future__ import annotations
import argparse,hashlib,json,os,shutil,subprocess,sys,tempfile
from pathlib import Path
from .geometry import plate_proposal,GeometryError
from .importers import load_scan,ScanError,sampling_provenance


def main(argv=None):
    parser=argparse.ArgumentParser(prog='scan2cad-recovery reconstruct')
    parser.add_argument('input',type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--scale-mm-per-source-unit',type=float,required=True)
    parser.add_argument('--reference-id',type=str,required=True)
    parser.add_argument('--confirm-scale',action='store_true')
    parser.add_argument('--confirm-cad',action='store_true')
    args=parser.parse_args(argv)
    if args.input.suffix.lower() not in ('.ply','.obj','.stl'):
        parser.error('Only PLY, OBJ and STL are supported')
    if not args.input.is_file() or args.input.is_symlink():parser.error('Invalid or symlinked input file')
    if args.output.exists() or args.output.is_symlink():parser.error('Output directory must not exist')
    import math
    if not args.confirm_scale or not args.confirm_cad:
        parser.error('Both explicit --confirm-scale and --confirm-cad are required')
    if not math.isfinite(args.scale_mm_per_source_unit) or not 0<args.scale_mm_per_source_unit<=1e6:
        parser.error('Invalid scale')
    if not 3<=len(args.reference_id.strip())<=160:parser.error('Invalid reference ID')
    source_sha=hashlib.sha256(args.input.read_bytes()).hexdigest()
    try:
        scan=load_scan(args.input,args.input.suffix[1:].lower())
        proposal=plate_proposal(scan*args.scale_mm_per_source_unit)
    except (ScanError,GeometryError) as exc:
        print(json.dumps({'status':'REFUSED','code':str(exc)}),file=sys.stderr)
        return 2
    # An already acknowledged geometry hypothesis still carries its provenance.
    stage=Path(tempfile.mkdtemp(prefix='.scan2cad-cli-',dir=args.output.parent))
    try:
        source_report={'status':'IMPORTED','source_sha256':source_sha,
            'source_path':args.input.name,'point_count':len(scan),
            'scale_mm_per_source_unit':args.scale_mm_per_source_unit,
            'scale_reference_id':args.reference_id,'scale_status':'USER_CONFIRMED',
            'sampling':sampling_provenance(args.input,args.input.suffix[1:].lower(),len(scan))}
        (stage/'import_report.json').write_text(json.dumps(source_report,indent=2)+'\n')
        (stage/'observations.json').write_text(json.dumps(proposal,indent=2)+'\n')
        param_path=stage/'parameters.json';param_path.write_text(json.dumps(proposal['parameters']))
        env={k:v for k,v in os.environ.items() if k.lower() in ('path','home','userprofile','systemroot','windir','tmp','temp','ld_library_path','virtual_env')}
        env['PYTHONPATH']=str(Path(__file__).resolve().parent.parent)
        result=subprocess.run([sys.executable,'-m','scan2cad_recovery.cad_worker','--params',str(param_path),
                               '--output',str(stage/'cad')],env=env,capture_output=True,text=True,timeout=75)
        if result.returncode!=0:
            print(result.stdout[-1000:],file=sys.stderr)
            return 2
        for name in ('model.cad.json','model.py','model.step','model.stl','validation.json'):
            os.replace(stage/'cad'/name,stage/name)
        shutil.rmtree(stage/'cad')
        param_path.unlink()
        # Atomic directory publish on the same filesystem. No overwrite.
        os.replace(stage,args.output)
        stage=None
        print(json.dumps({'status':'INSUFFICIENT_DATA','output':str(args.output),
                          'step_sha256':hashlib.sha256((args.output/'model.step').read_bytes()).hexdigest()}))
        return 0
    finally:
        if stage is not None and stage.exists():shutil.rmtree(stage)

if __name__=='__main__':raise SystemExit(main())
