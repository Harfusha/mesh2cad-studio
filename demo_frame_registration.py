"""Deterministic synthetic registration evidence; no real scan or human approval.

Usage: python demo_frame_registration.py --output evidence/frame_registration_stage5
"""
from __future__ import annotations
import argparse
import hashlib
import json
import tempfile
from pathlib import Path
import cadquery as cq
import numpy as np
from fastapi.testclient import TestClient
from fixtures.make_plate import points
from scan2cad_recovery.frame_registration import rigid_matrix
from scan2cad_recovery.api import create_app
from scan2cad_recovery.audit import audit_workspace
from scan2cad_recovery.workspace_backup import create,restore,verify


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    r=np.asarray(rigid_matrix([0,0,30],[0,0,0]))[:3,:3]
    pts=points()@r.T+np.array([11.,-7.,3.])
    ply=('\n'.join(['ply','format ascii 1.0',f'element vertex {len(pts)}',
        'property float x','property float y','property float z','end_header']+
        [' '.join(f'{v:.10f}' for v in p) for p in pts])+'\n').encode('ascii')
    (out/'synthetic_rotated_plate.ply').write_bytes(ply)
    with tempfile.TemporaryDirectory(prefix='scan2cad-stage5-demo-') as tmp:
        home=Path(tmp)/'workspace';token='demo-testing-only-'+('T'*32)
        app=create_app(home,token=token)
        with TestClient(app,headers={'Authorization':'Bearer '+token}) as client:
            proj=client.post('/api/v1/projects',json={'name':'Known synthetic 30-degree pose'}).json()
            pid=proj['id'];base=f'/api/v1/projects/{pid}'
            upload=client.post(base+'/upload?expected_revision=0&filename=rotated.ply',
                content=ply,headers={'Content-Type':'application/octet-stream'})
            assert upload.status_code==201,upload.text
            aid=upload.json()['asset_id']
            cal=client.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
                'scale_mm_per_source_unit':1.,'reference_id':'synthetic-mm-fixture',
                'user_confirmed':True})
            assert cal.status_code==200,cal.text
            ri=np.asarray(rigid_matrix([0,0,-30],[0,0,0]))[:3,:3]
            t=-(ri@np.array([11.,-7.,3.]))
            reg=client.post(base+'/frame/register',json={'expected_revision':2,'asset_id':aid,
                'rotation_deg':[0.,0.,-30.],'translation_mm':t.tolist(),
                'reference_id':'synthetic-known-inverse','user_confirmed':True})
            assert reg.status_code==201,reg.text
            registration=reg.json()
            preview=client.get(base+f'/assets/{aid}/preview?max_points=1200')
            assert preview.status_code==200 and preview.json()['frame_id']=='PART_LOCAL'
            proposed=client.post(base+'/analyze',json={'expected_revision':3,'asset_id':aid})
            assert proposed.status_code==201,proposed.text
            proposal=proposed.json();assert proposal['status']=='REVIEW_REQUIRED'
            cad=client.post(base+'/cad/build',json={'expected_revision':4,'asset_id':aid,
                'proposal_id':proposal['proposal_id'],'user_confirmed':True,**proposal['parameters']})
            assert cad.status_code==201,cad.text
            built=cad.json();assert built['validation']['status']=='INSUFFICIENT_DATA'
            for name,artifact in built['artifacts'].items():
                response=client.get(artifact['url'])
                assert response.status_code==200
                assert hashlib.sha256(response.content).hexdigest()==artifact['sha256']
                (out/name).write_bytes(response.content)
            frame_doc=client.get(base+'/frame/'+aid).json()
            (out/'confirmed_frame_test_harness.json').write_text(json.dumps(frame_doc,indent=2,ensure_ascii=False)+'\n')
            (out/'review_required_proposal.json').write_text(json.dumps(proposal,indent=2,ensure_ascii=False)+'\n')
            design=client.post(base+'/design-around/propose',json={
                'expected_revision':5,'asset_id':aid,'reference_frame_confirmed':True,
                'clearance_mm':.3,'wall_mm':4.,'guard_height_mm':8.,'hole_diameter_mm':2.,
                'assembly_travel_mm':25.,'assembly_direction':'APPROACH_NEG_Z',
                'forbidden_volumes':[]})
            assert design.status_code==201,design.text
            plan=design.json()
            assert plan['registration_sha256']==registration['sha256']
            guard=client.post(base+'/design-around/build',json={'expected_revision':6,'asset_id':aid,
                'design_proposal_id':plan['design_proposal_id'],
                'mounting_points':plan['suggested_mounting_points'],
                'user_confirmed':True,'acknowledge_incomplete_scan':True})
            assert guard.status_code==201,guard.text
            finished=guard.json()
            for name,artifact in finished['artifacts'].items():
                response=client.get(artifact['url'])
                assert response.status_code==200
                assert hashlib.sha256(response.content).hexdigest()==artifact['sha256']
                (out/('guard_'+name)).write_bytes(response.content)
            (out/'design_proposal.json').write_text(json.dumps(plan,indent=2,ensure_ascii=False)+'\n')
        check=audit_workspace(home)
        assert check['status']=='PASS',check
        (out/'workspace_audit.json').write_text(json.dumps(check,indent=2,ensure_ascii=False)+'\n')
        backup=create(home,out/'registered_workspace.s2cbak')
        assert verify(out/'registered_workspace.s2cbak')['status']=='VERIFIED'
        restored=Path(tmp)/'restored'
        assert restore(out/'registered_workspace.s2cbak',restored)['status']=='RESTORED'
        assert audit_workspace(restored)['status']=='PASS'
        native_plate=cq.importers.importStep(str(out/'model.step')).val()
        native_guard=cq.importers.importStep(str(out/'guard_guard.step')).val()
        assert native_plate.isValid() and native_guard.isValid()
        report={'status':'PASS_SYNTHETIC_ONLY','points':len(pts),
            'source_sha256':hashlib.sha256(ply).hexdigest(),
            'scale_confirmation':'SIMULATED_BY_TEST_HARNESS',
            'frame_confirmation':'SIMULATED_BY_TEST_HARNESS',
            'cad_confirmation':'SIMULATED_BY_TEST_HARNESS',
            'frame_sha256':registration['sha256'],
            'frame_id':'PART_LOCAL','source_frame_id':'SCAN_CALIBRATED',
            'cad_volume_mm3':native_plate.Volume(),'guard_volume_mm3':native_guard.Volume(),
            'cad_status':'INSUFFICIENT_DATA','design_status':'UNKNOWN_DUE_TO_INCOMPLETE_SCAN',
            'solid_count':[len(native_plate.Solids()),len(native_guard.Solids())],
            'backup_status':backup['status'],'backup_restored_and_audited':True,
            'untested':['physical scans','Windows Tauri installer','automated ICP','OpenCode/MCP/GPU']}
        (out/'demo_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
        print(json.dumps({'status':'PASS','synthetic_points':len(pts),
              'cad_volume_mm3':native_plate.Volume(),'guard_volume_mm3':native_guard.Volume(),
              'backup':'RESTORED'},ensure_ascii=False))


if __name__=='__main__':main()
