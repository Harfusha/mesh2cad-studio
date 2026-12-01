import numpy as np
import pytest
import trimesh

from scan2cad_recovery import mcp_server
from scan2cad_recovery.services.candidate_validation_service import validate_candidate_geometry
from scan2cad_recovery.scan_cleaning import propose_cross_mesh, validate_cross_against_original
from test_cross_mesh_evidence import mesh
from test_scan_cleaning_mcp import _project_with_scans
pytestmark = pytest.mark.unit


def review(v,f):
    return propose_cross_mesh(v,f,cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0],tolerance=.02)


def verify(original_v,original_f,reduced_v,reduced_f,proposal):
    return validate_cross_against_original(original_v,original_f,reduced_v,reduced_f,
        proposal['added_triangles'],proposal['source_face_indices'],excluded_regions=[])


def test_all_three_source_faces_require_original_support():
    v,f=mesh();proposal=review(v,f)
    assert verify(v,f,v,f,proposal)['safe_added_indices'].tolist()==[0]
    missing=int(proposal['source_face_indices'][0,0])
    no_support=np.delete(f,missing,axis=0)
    assert len(verify(v,no_support,v,f,proposal)['safe_added_indices'])==0
    reversed_faces=f.copy();reversed_faces[missing]=reversed_faces[missing][[0,2,1]]
    assert len(verify(v,reversed_faces,v,f,proposal)['safe_added_indices'])==0


def test_inferred_face_cannot_overlap_original_or_protected_area():
    v,f=mesh();proposal=review(v,f)
    t=proposal['added_triangles'][0];start=len(v)
    combined=np.vstack([v,t]);with_overlap=np.vstack([f,[start,start+1,start+2]])
    assert len(verify(combined,with_overlap,v,f,proposal)['safe_added_indices'])==0
    protected=validate_cross_against_original(v,f,v,f,proposal['added_triangles'],proposal['source_face_indices'],
        excluded_regions=[{'center':[-5.1,-3.1,0],'radius':.03}])
    assert len(protected['safe_added_indices'])==0


def test_dense_cross_mesh_can_be_reviewed_after_safe_reduction(tmp_path,monkeypatch):
    store,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces=mesh();dense=trimesh.creation.icosphere(subdivisions=5,radius=1.)
    small=trimesh.Trimesh(vertices=vertices,faces=faces,process=False)
    source=trimesh.util.concatenate((dense,small));assert len(source.faces)>20_000
    path=tmp_path/'dense-cross.stl';source.export(path);original=path.read_bytes()
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'test scanner units')
    proposal=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',cal['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    review=proposal['mesh_review']
    assert review['status']=='REVIEW_REQUIRED',review
    assert review['original_face_count']==len(source.faces) and review['added_face_count']>=1
    assert review['simplification_deviation']['kind']=='SAMPLED_ESTIMATE'
    assert review['original_support_complete'] is False and review['mask_sha256']
    with store.connect() as c:
        asset=store.row(c,'assets',scan['asset_id'],project)
        assert store.read_checked(project,asset['relative_path'],asset['sha256'])==original
    result=mcp_server.scan_cleaning_confirm(project,proposal['workflow_id'],proposal['revision'],True,
        mesh_mask_sha256=review['mask_sha256'], proposal_sha256=proposal['proposal_sha256'])
    assert result['candidate_created'] and result['validation']['status']=='OPEN_SURFACE'
    assert result['step_path'] and result['unknown_regions']
    assert result['simplification_deviation']['kind']=='SAMPLED_ESTIMATE'
    assert validate_candidate_geometry(store,project,result['candidate_id'])['status']=='OPEN_SURFACE'
    with store.connect() as c:
        asset=store.row(c,'assets',scan['asset_id'],project)
        assert store.read_checked(project,asset['relative_path'],asset['sha256'])==original


def test_dense_uncalibrated_cross_uses_source_units_and_cannot_build(tmp_path,monkeypatch):
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces=mesh()
    source=trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=5),
                                     trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path=tmp_path/'uncalibrated.stl';source.export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    proposal=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',scan['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    review=proposal['mesh_review'];deviation=review['simplification_deviation']
    assert proposal['coordinate_space']=='SOURCE_UNITS'
    assert review['reason']=='CALIBRATION_REQUIRED' and review['mask_sha256'] is None
    assert 'max_source_units' in deviation and 'max_mm' not in deviation


def test_dense_cross_candidate_over_real_mcp_stdio(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    _,project,_,_,_=_project_with_scans(tmp_path)
    vertices,faces=mesh()
    source=trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=5),
                                     trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path=tmp_path/'dense-mcp.stl';source.export(path)

    async def run():
        params=StdioServerParameters(command=sys.executable,args=['-m','scan2cad_recovery.mcp_server','--data-dir',str(tmp_path)])
        async with stdio_client(params) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                await session.initialize()
                async def call(name,args):
                    result=await session.call_tool(name,args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                scan=await call('project_add_scan',{'project_id':project,'input_path':str(path),'expected_revision':3})
                cal=await call('scan_set_scale',{'project_id':project,'asset_id':scan['asset_id'],
                    'expected_revision':scan['revision'],'scale_mm_per_source_unit':1.,'reference_id':'test scanner units'})
                preview=await call('symmetry_repair_propose',{'project_id':project,'asset_id':scan['asset_id'],
                    'expected_revision':cal['revision'],'mode':'MIRROR_CROSS','cross_origin':[0,0,0],
                    'normal_u':[1,0,0],'normal_v':[0,1,0]})
                assert preview['mesh_review']['original_face_count']==len(source.faces)
                assert preview['mesh_review']['simplification_deviation']['kind']=='SAMPLED_ESTIMATE'
                args={'project_id':project,'workflow_id':preview['workflow_id'],'expected_revision':preview['revision'],
                      'mesh_mask_sha256':preview['mesh_review']['mask_sha256'],
                      'proposal_sha256':preview['proposal_sha256']}
                assert (await call('scan_cleaning_confirm',{**args,'confirmed':False}))['status']=='NEEDS_CONFIRMATION'
                result=await call('scan_cleaning_confirm',{**args,'confirmed':True})
                assert result['candidate_created'] and result['validation']['status']=='OPEN_SURFACE'
                assert result['step_path'] and result['unknown_regions']
    anyio.run(run)
