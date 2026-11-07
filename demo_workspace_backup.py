"""Synthetic 0.4.0 evidence: two projects, cad + DA, backup and restore.

User confirmation in this demo is SIMULATED by test harness, not by a person.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.audit import audit_workspace
from scan2cad_recovery.workspace_backup import create,verify,restore

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'evidence'/'workspace_backup_stage4'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    token='synthetic-demo-token-012345678901234567890'
    raw=(ROOT/'fixtures/synthetic_four_hole_plate.ply').read_bytes()
    with tempfile.TemporaryDirectory(prefix='s2c-synthetic-backup-') as td:
        workspace=Path(td)/'original'
        app=create_app(workspace,token=token)
        with TestClient(app,headers={'Authorization':'Bearer '+token}) as c:
            project_ids=[]
            for mode in ('CAD_RECONSTRUCTION','DESIGN_AROUND'):
                p=c.post('/api/v1/projects',json={'name':'Synthetic '+mode})
                assert p.status_code==201,p.text
                pid=p.json()['id'];project_ids.append(pid);base=f'/api/v1/projects/{pid}'
                upload=c.post(base+'/upload?expected_revision=0&filename=synthetic.ply',
                    content=raw,headers={'Content-Type':'application/octet-stream'})
                assert upload.status_code==201,upload.text
                aid=upload.json()['asset_id']
                calibration=c.post(base+'/calibrate',json={
                    'expected_revision':1,'asset_id':aid,'scale_mm_per_source_unit':1.,
                    'reference_id':'SYNTHETIC_FIXTURE_NOT_A_PHYSICAL_REFERENCE','user_confirmed':True})
                assert calibration.status_code==200,calibration.text
                if mode=='CAD_RECONSTRUCTION':
                    proposal=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid})
                    assert proposal.status_code==201,proposal.text
                    j=proposal.json()
                    built=c.post(base+'/cad/build',json={'expected_revision':3,'asset_id':aid,
                        'proposal_id':j['proposal_id'],'user_confirmed':True,**j['parameters']})
                    assert built.status_code==201,built.text
                    artifacts=built.json()['artifacts']
                    for item in artifacts.values():
                        assert c.get(item['url']).status_code==200
                    (OUT/'synthetic_plate.step').write_bytes(c.get(artifacts['model.step']['url']).content)
                else:
                    proposal=c.post(base+'/design-around/propose',json={
                        'expected_revision':2,'asset_id':aid,'reference_frame_confirmed':True,
                        'clearance_mm':0.3,'wall_mm':4.0,'guard_height_mm':8.,
                        'hole_diameter_mm':2.,'assembly_travel_mm':25.,
                        'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[]})
                    assert proposal.status_code==201,proposal.text
                    j=proposal.json()
                    built=c.post(base+'/design-around/build',json={'expected_revision':3,
                        'asset_id':aid,'design_proposal_id':j['design_proposal_id'],
                        'mounting_points':j['suggested_mounting_points'],'user_confirmed':True,
                        'acknowledge_incomplete_scan':True})
                    assert built.status_code==201,built.text
                    assert built.json()['clearance_result']=='UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
                    artifacts=built.json()['artifacts']
                    (OUT/'synthetic_guard.step').write_bytes(c.get(artifacts['guard.step']['url']).content)
            assert audit_workspace(workspace)['status']=='PASS'
            archive=OUT/'synthetic_workspace.s2cbak'
            if archive.exists():archive.unlink()  # Script is idempotent only for synthetic fixture.
            details=create(workspace,archive)
            verified=verify(archive)
            restored=Path(td)/'restored'
            restore(archive,restored)
            after=audit_workspace(restored)
            assert after['status']=='PASS'
            separate=create_app(restored,token='post-restore-token-012345678901234567890')
            with TestClient(separate,headers={'Authorization':'Bearer post-restore-token-012345678901234567890'}) as c2:
                assert len(c2.get('/api/v1/projects').json())==2
                for pid in project_ids:
                    assert c2.get(f'/api/v1/projects/{pid}').json()['revision']==4
            report={'status':'PASS_SYNTHETIC_SOURCE_MODE','projects':2,
                'source_sha256':hashlib.sha256(raw).hexdigest(),
                'archive_sha256':details['sha256'],'archive_size_bytes':archive.stat().st_size,
                'cad_step_sha256':hashlib.sha256((OUT/'synthetic_plate.step').read_bytes()).hexdigest(),
                'design_step_sha256':hashlib.sha256((OUT/'synthetic_guard.step').read_bytes()).hexdigest(),
                'verified_file_count':verified['files'],'restored_audit':after,
                'validation_status':'INSUFFICIENT_DATA',
                'scan_type':'SYNTHETIC_ONLY',
                'calibration_confirmation':'SIMULATED_BY_TEST_HARNESS',
                'cad_approval':'SIMULATED_BY_TEST_HARNESS',
                'not_tested':['WINDOWS','PHYSICAL_SCANS','PRODUCTION_AI','SIGNED_BACKUP','ENCRYPTED_BACKUP']}
            (OUT/'demo_report.json').write_text(json.dumps(report,indent=2,sort_keys=True,ensure_ascii=False)+'\n')
            print(json.dumps({k:report[k] for k in ('status','projects','verified_file_count','archive_size_bytes')},ensure_ascii=False))


if __name__=='__main__':main()
