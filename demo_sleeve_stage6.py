"""Real synthetic sleeve -> hash-traced immutable CAD -> rebuild -> verified backup.

All confirmations by a test harness, not a human or an independent measurement.
"""
from __future__ import annotations
import argparse,hashlib,json,math,tempfile
from pathlib import Path
import cadquery as cq
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.audit import audit_workspace
from scan2cad_recovery.workspace_backup import create,restore,verify
from fixtures.make_sleeve import sleeve_points,save_ply


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    out=args.output.absolute()
    out.mkdir(parents=True,exist_ok=True)
    source=save_ply(sleeve_points(),out/'synthetic_annular_sleeve.ply')
    token='test-harness-demo-'+('W'*35)
    with tempfile.TemporaryDirectory(prefix='s2c-stage6-') as tmp:
        workspace=Path(tmp)/'workspace'
        with TestClient(create_app(workspace,token=token),headers={'Authorization':'Bearer '+token}) as c:
            project=c.post('/api/v1/projects',json={'name':'Synthetic annular sleeve'}).json()
            pid=project['id'];base=f'/api/v1/projects/{pid}'
            raw=source.read_bytes()
            upload=c.post(base+'/upload?expected_revision=0&filename=sleeve.ply',content=raw,
                headers={'Content-Type':'application/octet-stream'})
            assert upload.status_code==201,upload.text
            aid=upload.json()['asset_id']
            cal=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
                'scale_mm_per_source_unit':1.,'reference_id':'synthetic-reference',
                'user_confirmed':True})
            assert cal.status_code==200,cal.text
            register=c.post(base+'/frame/register',json={'expected_revision':2,'asset_id':aid,
                'rotation_deg':[0.,0.,0.],'translation_mm':[0.,0.,0.],
                'reference_id':'synthetic-local-coordinate-reference','user_confirmed':True})
            assert register.status_code==201,register.text
            proposal=c.post(base+'/analyze',json={'expected_revision':3,'asset_id':aid,
                'family':'COAXIAL_THROUGH_BORE_SLEEVE'})
            assert proposal.status_code==201,proposal.text
            doc=proposal.json();assert doc['status']=='REVIEW_REQUIRED'
            (out/'proposal_REVIEW_REQUIRED.json').write_text(json.dumps(doc,indent=2)+'\n')
            approved=c.post(base+'/cad/build/sleeve',json={'expected_revision':4,'asset_id':aid,
                'proposal_id':doc['proposal_id'],'user_confirmed':True,**doc['parameters']})
            assert approved.status_code==201,approved.text
            built=approved.json()
            change=c.post(base+'/cad/candidates/'+built['candidate_id']+'/rebuild',json={
                'expected_revision':5,'user_confirmed':True,
                'changes':{'outer_radius':15.75},'unlock_parameters':['outer_radius']})
            assert change.status_code==201,change.text
            new=change.json();assert new['revision']==6
            for prefix,item in (('first',built),('rebuilt',new)):
                for kind,meta in item['artifacts'].items():
                    response=c.get(meta['url'])
                    assert response.status_code==200
                    assert hashlib.sha256(response.content).hexdigest()==meta['sha256']
                    (out/(prefix+'_'+kind)).write_bytes(response.content)
            assert c.get(base).json()['revision']==6
            assert new['validation']['status']=='INSUFFICIENT_DATA'
        pre=audit_workspace(workspace);assert pre['status']=='PASS',pre
        backup=create(workspace,out/'synthetic_sleeve_workspace.s2cbak')
        assert verify(out/'synthetic_sleeve_workspace.s2cbak')['status']=='VERIFIED'
        restored=Path(tmp)/'restored'
        assert restore(out/'synthetic_sleeve_workspace.s2cbak',restored)['status']=='RESTORED'
        assert audit_workspace(restored)['status']=='PASS'
        with TestClient(create_app(restored,token=token),headers={'Authorization':'Bearer '+token}) as client:
            assert client.get(base).json()['revision']==6
            refetched=client.get(base+'/cad/candidates/'+new['candidate_id'])
            assert refetched.status_code==200
            assert refetched.json()['lineage']['parent_candidate_id']==built['candidate_id']
        before=cq.importers.importStep(str(out/'first_model.step')).val()
        after=cq.importers.importStep(str(out/'rebuilt_model.step')).val()
        assert before.isValid() and after.isValid() and len(before.Solids())==len(after.Solids())==1
        report={'status':'PASS_SYNTHETIC_ONLY','synthetic_points':len(sleeve_points()),
            'source_sha256':hashlib.sha256(raw).hexdigest(),
            'initial_parameters':doc['parameters'],'rebuilt_outer_radius_mm':15.75,
            'initial_volume_mm3':before.Volume(),'rebuilt_volume_mm3':after.Volume(),
            'formula':'pi*(outer_radius**2-bore_radius**2)*height',
            'cad_status':'INSUFFICIENT_DATA',
            'scale_and_frame_approval':'SIMULATED_TEST_HARNESS_NOT_A_HUMAN',
            'cad_approval':'SIMULATED_TEST_HARNESS_NOT_A_HUMAN',
            'raw_unchanged':True,'project_revision':6,
            'immutable_cad_parent_id':built['candidate_id'],'rebuilt_cad_id':new['candidate_id'],
            'snapshot_backup_restored_and_audited':True,'backup_sha256':backup['sha256'],
            'unverified':['Windows native installer','physical scans','independent observability',
                'AI OpenCode MCP GPU','full v10.0 feature coverage']}
        (out/'demo_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
        print(json.dumps({'status':report['status'],'volume':before.Volume(),
          'rebuilt_volume':after.Volume(),'backup':'RESTORED'},ensure_ascii=False))

if __name__=='__main__':main()
