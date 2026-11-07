"""Only explicit, deterministic plate CAD; runs outside FastAPI process."""
from __future__ import annotations
import argparse,json,math
from pathlib import Path
import cadquery as cq


class BuildError(ValueError):pass


def check(p):
    for k in ('length','width','thickness','hole_diameter','pitch_x','pitch_y'):
        v=p.get(k)
        if not isinstance(v,(float,int)) or isinstance(v,bool) or not math.isfinite(v) or not 0<v<=10_000:
            raise BuildError('INVALID_CAD_PARAMETER:'+k)
    l,w,t,d,px,py=(p[k] for k in ('length','width','thickness','hole_diameter','pitch_x','pitch_y'))
    if px+d>=l or py+d>=w:raise BuildError('HOLES_OUTSIDE_BODY')
    if d>=px or d>=py:raise BuildError('OVERLAPPING_HOLES')
    if t>=min(l,w):raise BuildError('INVALID_THICKNESS')


def build(p:dict,directory:Path):
    check(p)
    directory.mkdir(parents=True,exist_ok=False)
    l,w,t,d,px,py=(p[k] for k in ('length','width','thickness','hole_diameter','pitch_x','pitch_y'))
    holes=[(x,y) for x in (-px/2,px/2) for y in (-py/2,py/2)]
    body=cq.Workplane('XY').box(l,w,t,centered=(True,True,False))
    body=body.faces('>Z').workplane().pushPoints(holes).hole(d)
    shape=body.val()
    if not shape.isValid() or len(shape.Solids())!=1:raise BuildError('INVALID_BREP')
    expected=l*w*t-4*math.pi*(d/2)**2*t
    if abs(shape.Volume()-expected)>max(1e-5,expected*1e-7):
        raise BuildError('B_REP_VOLUME_MISMATCH')
    cq.exporters.export(body,str(directory/'model.step'))
    cq.exporters.export(body,str(directory/'model.stl'))
    imported=cq.importers.importStep(str(directory/'model.step')).val()
    if not imported.isValid() or len(imported.Solids())!=1 or abs(imported.Volume()-expected)>max(1e-4,expected*1e-6):
        raise BuildError('STEP_ROUNDTRIP_FAILED')
    ir={'schema_version':1,'units':'mm','frame_id':'PART_LOCAL','parameters':{
        k:{'value':float(v),'source':'USER_CONFIRMED','locked':True} for k,v in p.items()},
        'features':[{'id':'base','operation':'EXTRUDED_RECTANGLE',
                     'parameters':{'length':'length','width':'width','height':'thickness'}},
                    {'id':'holes','operation':'HOLE_PATTERN','depends_on':['base'],
                     'target':'base','rows':2,'columns':2,
                     'diameter':'hole_diameter','pitch_x':'pitch_x','pitch_y':'pitch_y','depth_mode':'THROUGH'}],
        'result_feature_id':'holes'}
    (directory/'model.cad.json').write_text(json.dumps(ir,indent=2,sort_keys=True)+'\n')
    # An editable reconstruction script, not eval'd by this application's API.
    source='''import cadquery as cq
length={length!r}; width={width!r}; thickness={thickness!r}
hole_diameter={hole_diameter!r}; pitch_x={pitch_x!r}; pitch_y={pitch_y!r}
points=[(x,y) for x in (-pitch_x/2,pitch_x/2) for y in (-pitch_y/2,pitch_y/2)]
model=cq.Workplane('XY').box(length,width,thickness,centered=(True,True,False))
model=model.faces('>Z').workplane().pushPoints(points).hole(hole_diameter)
'''.format(**p)
    (directory/'model.py').write_text(source)
    report={'status':'INSUFFICIENT_DATA','reason':'OBSERVABILITY_MASK_NOT_AVAILABLE',
       'brep_valid':True,'solids':1,'step_roundtrip':True,
       'volume_mm3':shape.Volume(),'expected_analytic_volume_mm3':expected,
       'critical_feature_count':4,'not_metrological_certification':True}
    (directory/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
    return report



def check_sleeve(p):
    from .contracts import validate_sleeve_dimensions
    try:validate_sleeve_dimensions(p)
    except ValueError as exc:raise BuildError(str(exc)) from exc


def build_sleeve(p,directory:Path):
    """Native parametrically editable concentric annulus with through bore."""
    check_sleeve(p)
    directory.mkdir(parents=True,exist_ok=False)
    outer,inner,height=(p[k] for k in ('outer_radius','bore_radius','height'))
    body=cq.Workplane('XZ').polyline([(inner,0),(outer,0),(outer,height),(inner,height)]).close().revolve(360,(0,0),(0,1))
    shape=body.val();volume=math.pi*(outer*outer-inner*inner)*height
    if not shape.isValid() or len(shape.Solids())!=1 or abs(shape.Volume()-volume)>max(1e-5,volume*1e-7):
        raise BuildError('SLEEVE_BREP_INVALID')
    cq.exporters.export(body,str(directory/'model.step'))
    cq.exporters.export(body,str(directory/'model.stl'))
    imported=cq.importers.importStep(str(directory/'model.step')).val()
    if not imported.isValid() or len(imported.Solids())!=1 or abs(imported.Volume()-volume)>max(1e-4,volume*1e-6):
        raise BuildError('SLEEVE_STEP_ROUNDTRIP_FAILED')
    ir={'schema_version':1,'units':'mm','frame_id':'PART_LOCAL','family':'COAXIAL_THROUGH_BORE_SLEEVE',
        'parameters':{k:{'value':float(v),'source':'USER_CONFIRMED','locked':True} for k,v in p.items()},
        'features':[{'id':'sleeve_profile','operation':'REVOLVE',
                     'profile':'ANNULAR_SECTION','outer_radius':'outer_radius',
                     'inner_radius':'bore_radius','height':'height','axis':'Z',
                     'bore_depth_mode':'THROUGH'}],
        'result_feature_id':'sleeve_profile'}
    (directory/'model.cad.json').write_text(json.dumps(ir,indent=2,sort_keys=True)+'\n')
    (directory/'model.py').write_text("import cadquery as cq\nouter_radius={outer_radius!r}; bore_radius={bore_radius!r}; height={height!r}\nmodel=cq.Workplane('XZ').polyline([(bore_radius,0),(outer_radius,0),(outer_radius,height),(bore_radius,height)]).close().revolve(360,(0,0),(0,1))\n".format(**p))
    report={'status':'INSUFFICIENT_DATA','reason':'OBSERVABILITY_MASK_NOT_AVAILABLE',
       'brep_valid':True,'solids':1,'step_roundtrip':True,'volume_mm3':shape.Volume(),
       'expected_analytic_volume_mm3':volume,'critical_feature_count':2,
       'family':'COAXIAL_THROUGH_BORE_SLEEVE','not_metrological_certification':True}
    (directory/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
    return report

def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument('--params',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--family',choices=['PLATE_FOUR_HOLES','COAXIAL_THROUGH_BORE_SLEEVE'],default='PLATE_FOUR_HOLES')
    args=ap.parse_args(argv)
    try:
        doc=json.loads(args.params.read_text())
        result=build_sleeve(doc,args.output) if args.family=='COAXIAL_THROUGH_BORE_SLEEVE' else build(doc,args.output)
    except (BuildError,ValueError,OSError) as e:
        print(json.dumps({'status':'REFUSED','reason':str(e)}));return 2
    print(json.dumps({'status':'DONE','validation':result['status']}));return 0

if __name__=='__main__':raise SystemExit(main())
