import numpy as np
from numpy.typing import NDArray
import pytest

from scan2cad_recovery.scan_cleaning import propose_cross_mesh
pytestmark = pytest.mark.unit


def mesh(
    missing: bool = True, missing_quadrant: int = 0
) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    vertices=[];faces=[]
    for offset in (0., 3.):
        base=np.array([[2.+offset, 3., 0.], [2.3+offset, 3., 0.], [2.+offset, 3.3, 0.]])
        for q in range(4):
            if missing and offset and q==missing_quadrant:continue
            t=base.copy();t[:,0]*=(-1 if not q&1 else 1);t[:,1]*=(-1 if not q&2 else 1)
            if (q in (1,2)):t=t[[0,2,1]]
            faces.append([len(vertices),len(vertices)+1,len(vertices)+2]);vertices.extend(t)
    return np.asarray(vertices),np.asarray(faces)


def propose(vertices,faces,**kwargs):
    return propose_cross_mesh(vertices,faces,cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0],tolerance=kwargs.pop('tolerance',.02),**kwargs)


def test_cross_uses_three_matching_faces_and_preserves_source():
    v,f=mesh();original=v.copy();result=propose(v,f)
    assert result['status']=='PREVIEW_ONLY' and result['candidate_created'] is False
    assert result['added_triangles'].shape==(1,3,3)
    assert np.all(result['added_triangles'][0][:,:2]<0)
    assert result['source_face_indices'].shape==(1,3)
    assert np.array_equal(v,original)


def test_cross_does_not_fill_protected_region():
    v,f=mesh();result=propose(v,f,excluded_regions=[{'center':[-5.1,-3.1,0], 'radius':.03}])
    assert len(result['added_triangles'])==0
    assert result['candidate_created'] is False


def test_cross_does_not_infer_when_face_shapes_disagree():
    v,f=mesh();v[12,2]=.1;v[13,2]=-.1
    result=propose(v,f,tolerance=.02)
    assert len(result['added_triangles'])==0


def test_cross_refuses_inconsistent_source_face_orientation():
    v,f=mesh();f[4]=f[4][[0,2,1]]
    assert len(propose(v,f)['added_triangles'])==0


def test_cross_does_not_duplicate_existing_or_ambiguous_faces():
    v,f=mesh(missing=False)
    assert len(propose(v,f)['added_triangles'])==0
    v,f=mesh();f=np.vstack([f,f[-1]])
    assert len(propose(v,f)['added_triangles'])==0


@pytest.mark.parametrize('quadrant',range(4))
def test_cross_infers_each_quadrant_with_consistent_winding(quadrant):
    v,f=mesh(missing_quadrant=quadrant);result=propose(v,f)
    tri=result['added_triangles'][0]
    assert (tri[:,0].mean()>0)==bool(quadrant&1)
    assert (tri[:,1].mean()>0)==bool(quadrant&2)
    assert np.cross(tri[1]-tri[0],tri[2]-tri[0])[2]>0


def test_cross_face_evidence_respects_rotated_and_shifted_planes():
    v,f=mesh();angle=np.deg2rad(31.)
    rotation=np.array([[np.cos(angle),-np.sin(angle),0],[np.sin(angle),np.cos(angle),0],[0,0,1.]])
    shift=np.array([7.,-3.,2.]);transformed=v@rotation.T+shift
    result=propose_cross_mesh(transformed,f,cross_origin=shift,normal_u=rotation[:,0],normal_v=rotation[:,1],tolerance=.02)
    assert result['added_triangles'].shape==(1,3,3)
    expected=propose(v,f)['added_triangles'][0]@rotation.T+shift
    assert np.allclose(result['added_triangles'][0],expected)


def test_cross_rejects_insufficient_samples_and_invalid_planes():
    v,f=mesh();assert len(propose(v,f[:2])['added_triangles'])==0
    with pytest.raises(ValueError,match='CROSS_DEFINITION_INVALID'):
        propose_cross_mesh(v,f,cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[1,0,0],tolerance=.02)


def test_mesh_evidence_is_exposed_on_cross_preview_and_resume(tmp_path,monkeypatch):
    import trimesh
    from scan2cad_recovery import mcp_server
    from test_scan_cleaning_mcp import _project_with_scans
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    v,f=mesh();path=tmp_path/'partial.stl'
    trimesh.Trimesh(vertices=v,faces=f,process=False).export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    result=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',scan['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    review=result['mesh_review']
    assert review['candidate_created'] is False
    assert review['added_face_count']==1
    assert len(review['added_preview'])==1
    assert review['status']=='PREVIEW_ONLY'
    assert 'added_triangles' not in review
    resumed=mcp_server.scan_cleaning_resume(project,result['workflow_id'],result['revision'],
        excluded_regions=[{'center':[-5.1,-3.1,0], 'radius':.03}])
    assert resumed['mesh_review']['added_face_count']==0
    assert resumed['candidate_created'] is False


def test_mesh_evidence_flows_through_mcp_stdio(tmp_path):
    import anyio
    import json
    import sys
    import trimesh
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from test_scan_cleaning_mcp import _project_with_scans
    _,project,_,_,_=_project_with_scans(tmp_path)
    v,f=mesh();path=tmp_path/'partial.stl'
    trimesh.Trimesh(vertices=v,faces=f,process=False).export(path)
    async def run():
        server=StdioServerParameters(command=sys.executable,args=['-m','scan2cad_recovery.mcp_server','--data-dir',str(tmp_path)])
        async with stdio_client(server) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                await session.initialize()
                async def call(name,args):
                    reply=await session.call_tool(name,args)
                    assert not reply.isError
                    return json.loads(reply.content[0].text)
                scan=await call('project_add_scan',{'project_id':project,'input_path':str(path),'expected_revision':3})
                proposal=await call('symmetry_repair_propose',{'project_id':project,'asset_id':scan['asset_id'],
                    'mode':'MIRROR_CROSS','expected_revision':scan['revision'],'cross_origin':[0,0,0],
                    'normal_u':[1,0,0],'normal_v':[0,1,0]})
                assert proposal['mesh_review']['added_face_count']==1
                assert proposal['candidate_created'] is False
                changed=await call('scan_cleaning_resume',{'project_id':project,'workflow_id':proposal['workflow_id'],
                    'expected_revision':proposal['revision'],'excluded_regions':[{'center':[-5.1,-3.1,0],'radius':.03}]})
                assert changed['mesh_review']['added_face_count']==0
    anyio.run(run)
