"""Synthetic DA-001 end-to-end evidence generation (not physical acceptance)."""
from __future__ import annotations
import hashlib,json,shutil,tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.audit import audit_workspace

ROOT=Path(__file__).resolve().parent
SRC=ROOT/'fixtures/synthetic_four_hole_plate.ply'


def run(out:Path):
    if out.exists():raise ValueError('EVIDENCE_OUTPUT_ALREADY_EXISTS')
    out.mkdir(parents=True)
    token='TEST_HARNESS_ONLY_'+'X'*40
    with tempfile.TemporaryDirectory(prefix='scan2cad-da-evidence-') as t:
        work=Path(t)/'workspace'
        app=create_app(work,token)
        with TestClient(app,headers={'Authorization':'Bearer '+token}) as c:
            p=c.post('/api/v1/projects',json={'name':'Synthetic DA-001 noncontact frame'}).json()
            pid=p['id'];base=f'/api/v1/projects/{pid}'
            source=SRC.read_bytes()
            upload=c.post(base+'/upload?expected_revision=0&filename=synthetic.ply',content=source)
            assert upload.status_code==201,upload.text
            aid=upload.json()['asset_id']
            cal=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
                 'scale_mm_per_source_unit':1.,'reference_id':'SYNTHETIC_STANDARD',
                 'user_confirmed':True})
            assert cal.status_code==200,cal.text
            settings={'asset_id':aid,'reference_frame_confirmed':True,
                'clearance_mm':.3,'wall_mm':4.,'guard_height_mm':8.,
                'hole_diameter_mm':2.,'assembly_travel_mm':25.,
                'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[]}
            response=c.post(base+'/design-around/propose',json={'expected_revision':2,**settings})
            assert response.status_code==201,response.text
            proposal=response.json()
            assert proposal['collision_result']=='UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
            build=c.post(base+'/design-around/build',json={'expected_revision':3,'asset_id':aid,
                 'design_proposal_id':proposal['design_proposal_id'],
                 'mounting_points':proposal['suggested_mounting_points'],
                 'user_confirmed':True,'acknowledge_incomplete_scan':True})
            assert build.status_code==201,build.text
            constructed=build.json()
            assert constructed['validation']['step_reimport']
            exported={}
            for name,art in constructed['artifacts'].items():
                payload=c.get(art['url'])
                assert payload.status_code==200
                assert hashlib.sha256(payload.content).hexdigest()==art['sha256']
                path=out/name;path.write_bytes(payload.content)
                exported[name]=art['sha256']
            # Collision exists only during approach: final and starting
            # positions are clear, but 14..16 mm intersects swept bar.
            cable={'name':'cable-during-assembly',
                   'min_xyz_mm':[42.,-1.,14.], 'max_xyz_mm':[43.,1.,16.]}
            collided=c.post(base+'/design-around/propose',json={
                 **settings,'expected_revision':4,'forbidden_volumes':[cable]})
            assert collided.status_code==201,collided.text
            blocked=collided.json();assert blocked['collision_result']=='POSSIBLE_COLLISION'
            refused=c.post(base+'/design-around/build',json={'expected_revision':5,'asset_id':aid,
                'design_proposal_id':blocked['design_proposal_id'],
                'mounting_points':blocked['suggested_mounting_points'],
                'user_confirmed':True,'acknowledge_incomplete_scan':True})
            assert refused.status_code==409
            assert c.get(base).json()['revision']==5
            audit=audit_workspace(work)
            assert audit['status']=='PASS'
            (out/'synthetic_reference.ply').write_bytes(source)
            (out/'proposal.json').write_text(json.dumps(proposal,indent=2,sort_keys=True,ensure_ascii=False)+'\n')
            (out/'collision_blocked_proposal.json').write_text(json.dumps(blocked,indent=2,sort_keys=True,ensure_ascii=False)+'\n')
            (out/'audit.json').write_text(json.dumps(audit,indent=2,sort_keys=True,ensure_ascii=False)+'\n')
            evidence={'result':'SYNTHETIC_LINUX_SOURCE_MODE_PASS',
                  'status':'BUILT_UNVERIFIED','clearance_status':'UNKNOWN_DUE_TO_INCOMPLETE_SCAN',
                  'source_points':3986,'source_sha256':hashlib.sha256(source).hexdigest(),
                  'user_approval':'SIMULATED_ONLY_BY_TEST_HARNESS',
                  'frame_confirmation':'SIMULATED_ONLY_BY_TEST_HARNESS',
                  'calibration':'KNOWN_SYNTHETIC_SCALE',
                  'input_guard_mm':settings,'cad_design_id':constructed['design_id'],
                  'cad_volume_mm3':constructed['validation']['step_volume_mm3'],
                  'cad_solids':constructed['validation']['solid_count'],
                  'collision_at_path_interior_blocks_build':refused.status_code==409,
                  'sweep_method':'EXACT_CONTINUOUS_AXIS_Z_AABB_SWEEP_OF_FOUR_PRISMS',
                  'artifacts_sha256':exported,'project_audit':audit['status'],
                  'not_tested':['REAL_SCANS','INDEPENDENT_VISIBILITY','CONTACT_REGIONS',
                      'REAL_MOUNTING','WINDOWS','GPU','AI','FULL_DESIGN_AROUND']}
            (out/'demo_report.json').write_text(json.dumps(evidence,indent=2,sort_keys=True,ensure_ascii=False)+'\n')
            print(json.dumps({'status':evidence['result'],
                'solid_count':evidence['cad_solids'],
                'volume_mm3':evidence['cad_volume_mm3'],
                'collision_blocked':True,'audit':audit['status']}))

if __name__=='__main__':
    run(ROOT/'evidence'/'design_around_stage3')
