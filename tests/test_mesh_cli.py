from __future__ import annotations
import json,os,subprocess,sys,hashlib
from pathlib import Path
import cadquery as cq
import numpy as np
import pytest
import trimesh
from scan2cad_recovery.importers import load_scan,sampling_provenance
from scan2cad_recovery.geometry import plate_proposal
from conftest import PLY,ROOT
pytestmark = pytest.mark.unit


@pytest.fixture
def surface_files(tmp_path):
    body=cq.Workplane('XY').box(80,40,5,centered=(True,True,False))
    body=body.faces('>Z').workplane().pushPoints([(x,y) for x in (-30,30) for y in (-10,10)]).hole(5)
    stl=tmp_path/'plate.stl'
    cq.exporters.export(body,str(stl))
    obj=tmp_path/'plate.obj'
    mesh=trimesh.load(str(stl))
    obj.write_text(mesh.export(file_type='obj'))
    return stl,obj


@pytest.mark.parametrize('index', [0,1])
def test_surface_weighted_mesh_sampling_measures_holes(surface_files,index):
    path=surface_files[index]
    kind=path.suffix[1:]
    samples=load_scan(path,kind)
    assert len(samples)>=35_000
    np.testing.assert_allclose(samples,load_scan(path,kind))
    suggestion=plate_proposal(samples)['parameters']
    assert suggestion==pytest.approx(dict(length=80,width=40,thickness=5,hole_diameter=5,pitch_x=60,pitch_y=20),abs=.03)
    meta=sampling_provenance(path,kind,len(samples))
    assert meta['method']=='AREA_WEIGHTED_BARYCENTRIC'
    assert meta['source_mesh_sha256']==hashlib.sha256(path.read_bytes()).hexdigest()


def test_cli_reconstruct_outputs_editable_cad_and_valid_step(tmp_path):
    target=tmp_path/'generated'
    base=[sys.executable,'-m','scan2cad_recovery.cli',str(PLY),'--output',str(target),
          '--scale-mm-per-source-unit','1','--reference-id','fixture-known-scale',
          '--family','PLATE_FOUR_HOLES']
    env={**os.environ,'PYTHONPATH':str(ROOT)}
    not_approved=subprocess.run(base,env=env,capture_output=True,text=True)
    assert not_approved.returncode!=0 and not target.exists()
    done=subprocess.run(base+['--confirm-scale','--confirm-cad'],env=env,capture_output=True,text=True,timeout=70)
    assert done.returncode==0,done.stderr
    assert json.loads(done.stdout)['status']=='INSUFFICIENT_DATA'
    assert sorted(x.name for x in target.iterdir())==sorted(['model.step','model.stl','model.py','model.cad.json',
        'validation.json','observations.json','import_report.json'])
    model=cq.importers.importStep(str(target/'model.step')).val()
    assert model.isValid() and len(model.Solids())==1
    assert 'HOLE_PATTERN' in (target/'model.cad.json').read_text()
    assert json.loads((target/'validation.json').read_text())['status']=='INSUFFICIENT_DATA'
    assert json.loads((target/'import_report.json').read_text())['source_sha256']==hashlib.sha256(PLY.read_bytes()).hexdigest()
    repeat=subprocess.run(base+['--confirm-scale','--confirm-cad'],env=env,capture_output=True,text=True)
    assert repeat.returncode!=0


def test_cli_without_family_does_not_infer_four_hole_plate(tmp_path):
    target=tmp_path/'generated'
    command=[sys.executable,'-m','scan2cad_recovery.cli',str(PLY),'--output',str(target),
             '--scale-mm-per-source-unit','1','--reference-id','fixture-known-scale',
             '--confirm-scale','--confirm-cad']
    result=subprocess.run(command,env={**os.environ,'PYTHONPATH':str(ROOT)},
                          capture_output=True,text=True,timeout=70)

    if result.returncode==0:
        assert json.loads(result.stdout)['status']=='INSUFFICIENT_DATA'
        cad_ir=json.loads((target/'model.cad.json').read_text())
        assert cad_ir['family']=='GENERAL_ARBITRARY_BREP'
        validation=json.loads((target/'validation.json').read_text())
        assert validation['candidate_kind']=='OPEN_SURFACE'
        assert validation['solid_count']==0
        assert validation['step_roundtrip_valid'] is True
    else:
        assert result.returncode==2
        assert json.loads(result.stderr)=={
            'status':'REFUSED',
            'code':'POINT_CLOUD_PARTIAL_OPEN_SURFACE:NO_SAFE_TRIANGLES',
        }
        assert not target.exists()


def test_cli_rejects_invalid_input_before_creating_output(tmp_path):
    target=tmp_path/'missing'
    source=tmp_path/'bad.ply';source.write_bytes(b'Not a scan')
    call=subprocess.run([sys.executable,'-m','scan2cad_recovery.cli',str(source),
          '--output',str(target),'--scale-mm-per-source-unit','1',
          '--reference-id','known-reference','--confirm-scale','--confirm-cad'],
          env={**os.environ,'PYTHONPATH':str(ROOT)},capture_output=True,text=True)
    assert call.returncode==2 and not target.exists()


def test_cli_reconstruct_sleeve_family(tmp_path):
    sleeve_ply = ROOT / 'fixtures' / 'synthetic_annular_sleeve.ply'
    target = tmp_path / 'sleeve_out'
    cmd = [
        sys.executable, '-m', 'scan2cad_recovery.cli', str(sleeve_ply),
        '--output', str(target),
        '--scale-mm-per-source-unit', '1',
        '--reference-id', 'sleeve-cal-known',
        '--family', 'COAXIAL_THROUGH_BORE_SLEEVE',
        '--confirm-scale', '--confirm-cad',
    ]
    env = {**os.environ, 'PYTHONPATH': str(ROOT)}
    done = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=70)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out['status'] == 'INSUFFICIENT_DATA'
    assert (target / 'model.step').is_file()
    assert (target / 'model.stl').is_file()
    cad_ir = json.loads((target / 'model.cad.json').read_text())
    assert cad_ir['family'] == 'COAXIAL_THROUGH_BORE_SLEEVE'
    val = json.loads((target / 'validation.json').read_text())
    assert val['family'] == 'COAXIAL_THROUGH_BORE_SLEEVE'
    assert val['brep_valid'] is True


def test_binary_ply_export_and_roundtrip(tmp_path):
    from scan2cad_recovery.importers import write_binary_ply, read_ply
    pts = np.array([
        [1.0, 2.0, 3.0],
        [4.5, 5.5, 6.5],
        [-10.0, 20.0, 30.0],
        [100.25, 200.5, 300.75],
    ], dtype=np.float64)
    ply_path = tmp_path / "test_bin.ply"
    write_binary_ply(ply_path, pts, comments=["test export"])
    assert ply_path.is_file()
    read_pts = read_ply(ply_path)
    np.testing.assert_allclose(pts, read_pts, rtol=1e-6, atol=1e-6)


