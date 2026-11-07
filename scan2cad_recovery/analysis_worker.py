"""[D] Bounded untrusted geometry analysis subprocess.

Reads a verified, calibrated scan and optional *confirmed* immutable frame.
Never builds CAD or changes project state. Proposed dimensions remain REVIEW_REQUIRED.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
from .geometry import plate_proposal,GeometryError
from .sleeve_geometry import sleeve_proposal
from .bracket_geometry import bracket_proposal
from .importers import load_scan,ScanError,sampling_provenance
from .frame_registration import transform_points,verify_document,RegistrationError


def main(argv=None)->int:
    p=argparse.ArgumentParser()
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--kind',choices=['ply','obj','stl'],required=True)
    p.add_argument('--scale',type=float,required=True)
    p.add_argument('--registration',type=Path)
    p.add_argument('--family',choices=['PLATE_FOUR_HOLES','COAXIAL_THROUGH_BORE_SLEEVE','ANGLE_BRACKET_L'],default='PLATE_FOUR_HOLES')
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(argv)
    try:
        if not math.isfinite(args.scale) or not 0<args.scale<=1_000_000:
            raise GeometryError('INVALID_CALIBRATED_SCALE')
        reg=json.loads(args.registration.read_text(encoding='utf-8')) if args.registration else None
        if reg is not None:verify_document(reg,scale=args.scale)
        cloud=load_scan(args.source,args.kind)*args.scale
        sample=sampling_provenance(args.source,args.kind,len(cloud))
        values=transform_points(cloud,reg)
        if args.family=='COAXIAL_THROUGH_BORE_SLEEVE':
            if reg is None:raise GeometryError('SLEEVE_REQUIRES_CONFIRMED_PART_FRAME')
            proposal=sleeve_proposal(values)
        elif args.family=='ANGLE_BRACKET_L':
            proposal=bracket_proposal(values)
        else:proposal=plate_proposal(values)
        proposal['sampling_provenance']=sample
        proposal['source_frame_id']='PART_LOCAL' if reg else 'SCAN_CALIBRATED'
        # Input geometry is NEVER automatically accepted as an approved CAD.
        if proposal['status']!='REVIEW_REQUIRED':raise GeometryError('UNSAFE_PROPOSAL_STATUS')
        args.output.write_text(json.dumps(proposal,allow_nan=False,sort_keys=True)+'\n',encoding='utf-8')
    except (GeometryError,ScanError,RegistrationError,ValueError,TypeError,OSError) as exc:
        print(json.dumps({'status':'REFUSED','reason':str(exc)}))
        return 2
    print(json.dumps({'status':'REVIEW_REQUIRED','family':args.family}))
    return 0


if __name__=='__main__':raise SystemExit(main())
