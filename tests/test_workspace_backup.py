"""Portable workspace archive: full DAO+CAD restore and fail-closed inputs."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import stat
import zipfile
import pytest
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.audit import audit_workspace
from scan2cad_recovery.workspace_backup import create,restore,verify,BackupError,main
from conftest import project_and_import, PLY
pytestmark = pytest.mark.integration


def prepare(client):
    pid,asset=project_and_import(client)
    base=f'/api/v1/projects/{pid}'
    assert client.post(base+'/calibrate',json={'asset_id':asset,'expected_revision':1,
      'scale_mm_per_source_unit':1.,'reference_id':'measured-reference','user_confirmed':True}).status_code==200
    proposal=client.post(base+'/design-around/propose',json={'asset_id':asset,'expected_revision':2,
        'reference_frame_confirmed':True,'clearance_mm':.3,'wall_mm':4.,
        'guard_height_mm':8.,'hole_diameter_mm':2.,'assembly_travel_mm':25.,
        'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[]})
    assert proposal.status_code==201,proposal.text
    proposed=proposal.json()
    cad=client.post(base+'/design-around/build',json={'asset_id':asset,'expected_revision':3,
        'design_proposal_id':proposed['design_proposal_id'],
        'mounting_points':proposed['suggested_mounting_points'],
        'user_confirmed':True,'acknowledge_incomplete_scan':True})
    assert cad.status_code==201,cad.text
    return pid,asset,cad.json()


def test_create_verify_restore_and_reopen_with_actual_cad(fixture_client,tmp_path):
    client,root=fixture_client
    pid,aid,cad=prepare(client)
    assert audit_workspace(root)['status']=='PASS'
    pack=tmp_path/'workspace.s2cbak';new=tmp_path/'restored'
    record=create(root,pack)
    assert record['status']=='CREATED' and record['projects']==1 and record['files']>=8
    assert hashlib.sha256(pack.read_bytes()).hexdigest()==record['sha256']
    assert verify(pack)['files']==record['files']
    assert restore(pack,new)['status']=='RESTORED'
    assert not (new/'staging').exists()
    assert audit_workspace(new)['status']=='PASS'
    app=create_app(new,token='Z'*48)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'Z'*48}) as c:
        assert c.get(f'/api/v1/projects/{pid}').json()['revision']==4
        for item in cad['artifacts'].values():
            r=c.get(item['url'])
            assert r.status_code==200
            assert hashlib.sha256(r.content).hexdigest()==item['sha256']
        assert c.get(f'/api/v1/projects/{pid}/events').status_code==200

        proposal=c.post(f'/api/v1/projects/{pid}/design-around/propose',json={
            'expected_revision':4,'asset_id':aid,'reference_frame_confirmed':True,
            'clearance_mm':.3,'wall_mm':4.,'guard_height_mm':8.,'hole_diameter_mm':2.,
            'assembly_travel_mm':25.,'assembly_direction':'APPROACH_NEG_Z',
            'forbidden_volumes':[],
        })
        assert proposal.status_code==201,proposal.text
        proposal_doc=proposal.json()
        edited=c.post(f'/api/v1/projects/{pid}/design-around/build',json={
            'expected_revision':5,'asset_id':aid,
            'design_proposal_id':proposal_doc['design_proposal_id'],
            'mounting_points':proposal_doc['suggested_mounting_points'],
            'user_confirmed':True,'acknowledge_incomplete_scan':True,
        })
        assert edited.status_code==201,edited.text
        edited_doc=edited.json()
        assert edited_doc['revision']==6
        step_entry=next(
            entry for name,entry in edited_doc['artifacts'].items()
            if 'step' in name.lower()
        )
        step=c.get(step_entry['url'])
        assert step.status_code==200
        assert hashlib.sha256(step.content).hexdigest()==step_entry['sha256']
        assert b'ISO-10303-21' in step.content[:4096]
    assert audit_workspace(new)['status']=='PASS'
    assert verify(pack)['projects']==1


def test_e2e_large_encrypted_workspace_restore_and_continue_cad(fixture_client,tmp_path):
    import struct
    from scan2cad_recovery.store import Store, ident, utc

    client,root=fixture_client
    pid,asset,_=prepare(client)

    def propose_and_build(api_client,expected_revision,source_asset_id):
        base=f'/api/v1/projects/{pid}'
        proposal=api_client.post(base+'/design-around/propose',json={
            'expected_revision':expected_revision,'asset_id':source_asset_id,
            'reference_frame_confirmed':True,'clearance_mm':.3,'wall_mm':4.,
            'guard_height_mm':8.,'hole_diameter_mm':2.,'assembly_travel_mm':25.,
            'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[],
        })
        assert proposal.status_code==201,proposal.text
        document=proposal.json()
        built=api_client.post(base+'/design-around/build',json={
            'expected_revision':expected_revision+1,'asset_id':source_asset_id,
            'design_proposal_id':document['design_proposal_id'],
            'mounting_points':document['suggested_mounting_points'],
            'user_confirmed':True,'acknowledge_incomplete_scan':True,
        })
        assert built.status_code==201,built.text
        return built.json()

    first_revision=propose_and_build(client,4,asset)
    second_revision=propose_and_build(client,first_revision['revision'],asset)
    assert second_revision['revision']==8

    store=Store(root)
    large_stl=tmp_path/'84-mib.stl'
    import numpy as np

    size=84*1024*1024
    triangle_count=(size-84)//50
    assert 84+triangle_count*50==size
    with large_stl.open('wb') as output:
        output.write(b'Scan2CAD Audit2 backup fixture'.ljust(80,b'\0'))
        output.write(triangle_count.to_bytes(4,'little'))
        remaining=triangle_count
        while remaining:
            take=min(remaining,8192)
            rng=np.random.default_rng(remaining)
            bits=rng.integers(0,1<<32,size=(take,12),dtype=np.uint32)
            exponents=rng.integers(120,128,size=(take,12),dtype=np.uint32)
            vertices=((bits & np.uint32(0x807fffff)) | (exponents<<23)).view(np.float32)
            records=np.zeros((take,50),dtype=np.uint8)
            records[:,:48]=vertices.view(np.uint8).reshape(take,48)
            output.write(records.tobytes())
            remaining-=take
    large_asset_id=ident('asset')
    large_relative=f'raw/{large_asset_id}.stl'
    large_digest=store.publish(pid,large_relative,large_stl)
    now=utc()
    candidate_ids=[]
    with store.connect() as connection:
        connection.execute(
            'INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) '
            'VALUES(?,?,?,?,?,?,?)',
            (large_asset_id,pid,'stl',large_relative,large_digest,'large.stl',now),
        )
        candidate_ids=[row[0] for row in connection.execute(
            'SELECT DISTINCT candidate_id FROM artifacts WHERE project_id=? ORDER BY candidate_id',(pid,)
        )]
        design_revision_count=connection.execute(
            "SELECT count(DISTINCT candidate_id) FROM artifacts WHERE project_id=? AND relative_path LIKE 'designs/%'",
            (pid,),
        ).fetchone()[0]
        assert design_revision_count==3
        for index,(photo,content) in enumerate(((ident('photo'),b'reference A'),(ident('photo'),b'reference B'))):
            relative=f'reference_photos/{photo}.jpg'
            digest=store.publish(pid,relative,content)
            connection.execute(
                'INSERT INTO reference_photos(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) '
                'VALUES(?,?,?,?,?,?,?,?,?)',(photo,pid,relative,digest,f'view-{index}.jpg','image/jpeg',1,1,now),
            )
            connection.execute(
                'INSERT INTO photo_annotations(id,project_id,photo_id,revision,document,created_at) VALUES(?,?,?,?,?,?)',
                (ident('annotation'),pid,photo,1,'{}',now),
            )
        extra_candidate=ident('cad')
        for name,content in (('model.dxf',b'dxf'),('candidate.zip',b'zip'),('deviation_heatmap.ply',b'heatmap')):
            relative=f'cad/{extra_candidate}/{name}'
            digest=store.publish(pid,relative,content)
            connection.execute(
                'INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) '
                'VALUES(?,?,?,?,?,?,?)',(ident('artifact'),pid,extra_candidate,name,relative,digest,now),
            )
        connection.execute(
            'INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) '
            'VALUES(?,?,?,?,?,?,?,?)',
            (ident('workflow'),pid,'MULTISCAN_REGISTRATION','REVIEW_REQUIRED','MULTISCAN_REVIEW',
             json.dumps({'candidate_created':False}),now,now),
        )
    assert audit_workspace(root)['status']=='PASS'

    archive=tmp_path/'large-workspace.s2cenc'
    destination=tmp_path/'large-restored'
    passphrase='correct horse battery staple'
    created=create(root,archive,passphrase=passphrase)
    assert created['status']=='CREATED'
    assert archive.stat().st_size>=size*.9
    with archive.open('rb') as encrypted:
        magic=encrypted.read(len(b'S2C-WORKSPACE/2-ENC\n'))
        header_length=int.from_bytes(encrypted.read(4),'big')
        assert magic==b'S2C-WORKSPACE/2-ENC\n'
        encrypted.seek(header_length,1)
        encrypted_chunks=0
        while True:
            frame_length=int.from_bytes(encrypted.read(4),'big')
            if frame_length==0:
                break
            encrypted.seek(frame_length+16,1)
            encrypted_chunks+=1
    assert encrypted_chunks>=75
    assert verify(archive,passphrase=passphrase)['status']=='VERIFIED'
    assert restore(archive,destination,passphrase=passphrase)['status']=='RESTORED'
    assert audit_workspace(destination)['status']=='PASS'

    restored_store=Store(destination)
    with restored_store.connect() as connection:
        assert connection.execute('SELECT count(*) FROM reference_photos').fetchone()[0]==2
        assert connection.execute('SELECT count(*) FROM photo_annotations').fetchone()[0]==2
        assert connection.execute('SELECT count(DISTINCT candidate_id) FROM artifacts WHERE kind LIKE "%step%"').fetchone()[0]==3
        assert connection.execute("SELECT count(*) FROM workflows WHERE status='REVIEW_REQUIRED'").fetchone()[0]==1
    assert restored_store.path(pid,large_relative).stat().st_size==size

    app=create_app(destination,token='Y'*48)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'Y'*48}) as restored_client:
        assert restored_client.get(f'/api/v1/projects/{pid}').json()['revision']==8
        edited=propose_and_build(restored_client,8,asset)
        step_entry=next(entry for name,entry in edited['artifacts'].items() if 'step' in name.lower())
        response=restored_client.get(step_entry['url'])
        assert response.status_code==200
        assert hashlib.sha256(response.content).hexdigest()==step_entry['sha256']
        assert b'ISO-10303-21' in response.content[:4096]
    assert audit_workspace(destination)['status']=='PASS'


def test_new_unencrypted_backup_uses_versioned_manifest_and_roundtrips(fixture_client,tmp_path):
    from scan2cad_recovery.workspace_backup import FORMAT_V2
    client,root=fixture_client
    project_and_import(client)
    pack=tmp_path/'versioned.s2cbak';destination=tmp_path/'versioned-restore'
    record=create(root,pack)
    with zipfile.ZipFile(pack) as archive:
        manifest=json.loads(archive.read('manifest.json'))
    assert record['format']==FORMAT_V2
    assert manifest['format']==FORMAT_V2
    assert manifest['schema_version']==2
    assert verify(pack)['format']==FORMAT_V2
    assert restore(pack,destination)['format']==FORMAT_V2


def test_versioned_manifest_rejects_invalid_schema_version(fixture_client,tmp_path):
    client,root=fixture_client
    project_and_import(client)
    pack=tmp_path/'versioned.s2cbak';invalid=tmp_path/'invalid-schema.s2cbak'
    create(root,pack)
    with zipfile.ZipFile(pack) as source:
        entries={name:source.read(name) for name in source.namelist()}
    manifest=json.loads(entries['manifest.json'])
    manifest['schema_version']=1
    entries['manifest.json']=json.dumps(manifest).encode()
    with zipfile.ZipFile(invalid,'w') as archive:
        for name,content in entries.items():
            archive.writestr(name,content)
    with pytest.raises(BackupError,match='INVALID_MANIFEST_SCHEMA_VERSION'):
        verify(invalid)


def test_backup_contains_all_design_around_assets_and_lineage(fixture_client,tmp_path):
    c,root=fixture_client;pid,aid=project_and_import(c)
    base=f'/api/v1/projects/{pid}'
    c.post(base+'/calibrate',json={'asset_id':aid,'expected_revision':1,
      'scale_mm_per_source_unit':1.,'reference_id':'physical','user_confirmed':True})
    proposed=c.post(base+'/design-around/propose',json={'asset_id':aid,'expected_revision':2,
        'reference_frame_confirmed':True,'clearance_mm':.3,'wall_mm':4.,
        'guard_height_mm':8.,'hole_diameter_mm':2.,'assembly_travel_mm':25.,
        'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[]})
    assert proposed.status_code==201,proposed.text
    j=proposed.json()
    built=c.post(base+'/design-around/build',json={'asset_id':aid,'expected_revision':3,
        'design_proposal_id':j['design_proposal_id'],'mounting_points':j['suggested_mounting_points'],
        'user_confirmed':True,'acknowledge_incomplete_scan':True})
    assert built.status_code==201,built.text
    target=tmp_path/'all.s2cbak';dest=tmp_path/'restored';create(root,target)
    assert restore(target,dest)['status']=='RESTORED'
    assert audit_workspace(dest)['status']=='PASS'
    app=create_app(dest,token='U'*48)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'U'*48}) as client:
        for item in built.json()['artifacts'].values():
            r=client.get(item['url']);assert r.status_code==200
            assert hashlib.sha256(r.content).hexdigest()==item['sha256']


def test_missing_and_tampered_referenced_data_refuses_archive(fixture_client,tmp_path):
    c,root=fixture_client;pid,aid=project_and_import(c)
    raw=next((root/'project_files'/pid/'raw').glob('*.ply'))
    raw.write_bytes(raw.read_bytes()+b'TAMPER')
    with pytest.raises(BackupError,match='DATABASE_FILE_HASH_MISMATCH'):
        create(root,tmp_path/'bad.s2cbak')
    assert not (tmp_path/'bad.s2cbak').exists()
    raw.unlink()
    with pytest.raises(BackupError,match='REFERENCED_FILE_MISSING'):
        create(root,tmp_path/'missing.s2cbak')


def test_content_tampering_invalidates_manifest_and_restore(tmp_path,fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c)
    pack=tmp_path/'ok.s2cbak';create(root,pack)
    evil=tmp_path/'changed.s2cbak'
    with zipfile.ZipFile(pack) as src,zipfile.ZipFile(evil,'w') as out:
        for entry in src.infolist():
            blob=src.read(entry.filename)
            if entry.filename.endswith('.ply'):blob+=b'ATTACK'
            out.writestr(entry.filename,blob)
    with pytest.raises(BackupError,match='ARCHIVE_HASH_MISMATCH|INVALID_MANIFEST_FILE'):
        verify(evil)
    with pytest.raises(BackupError):restore(evil,tmp_path/'should-not-exist')
    assert not (tmp_path/'should-not-exist').exists()


def test_repacking_with_forged_manifest_still_requires_sqlite_hash(tmp_path,fixture_client):
    c,root=fixture_client;project,aid=project_and_import(c)
    src=tmp_path/'clean.s2cbak';create(root,src)
    evil=tmp_path/'forged.s2cbak'
    with zipfile.ZipFile(src) as archive:
        data={name:archive.read(name) for name in archive.namelist()}
    name=next(k for k in data if k.endswith('.ply'))
    data[name]+=b'ATTACK';meta=json.loads(data['manifest.json'])
    meta['files'][name]['size']=len(data[name]);meta['files'][name]['sha256']=hashlib.sha256(data[name]).hexdigest()
    data['manifest.json']=json.dumps(meta).encode()
    with zipfile.ZipFile(evil,'w') as z:
        for key,blob in data.items():z.writestr(key,blob)
    with pytest.raises(BackupError,match='DATABASE_FILE_HASH_MISMATCH'):
        verify(evil)


def test_path_traversal_and_extra_or_duplicate_zip_members_refused(fixture_client,tmp_path):
    c,root=fixture_client;pid,aid=project_and_import(c)
    pack=tmp_path/'original.s2cbak';create(root,pack)
    for attack in ('../escape.txt','workspace/../escape.txt','workspace/project_files/not-project/evil.ply'):
        changed=tmp_path/('evil-'+str(len(attack))+'.zip')
        with zipfile.ZipFile(pack) as old,zipfile.ZipFile(changed,'w') as z:
            for obj in old.infolist():z.writestr(obj.filename,old.read(obj.filename))
            z.writestr(attack,b'BAD')
        with pytest.raises(BackupError):restore(changed,tmp_path/'safe-destination')
        assert not (tmp_path/'escape.txt').exists()
    repeated=tmp_path/'duplicate.zip'
    with pytest.warns(UserWarning,match='Duplicate name'):
        with zipfile.ZipFile(pack) as old,zipfile.ZipFile(repeated,'w') as z:
            for obj in old.infolist():z.writestr(obj.filename,old.read(obj.filename))
            z.writestr('manifest.json',old.read('manifest.json'))
    with pytest.raises(BackupError,match='DUPLICATE'):verify(repeated)


def test_zip_symlink_member_is_rejected(fixture_client,tmp_path):
    c,root=fixture_client;project,aid=project_and_import(c)
    pack=tmp_path/'clean.s2cbak';create(root,pack)
    changed=tmp_path/'symlink.zip'
    with zipfile.ZipFile(pack) as old,zipfile.ZipFile(changed,'w') as z:
        for obj in old.infolist():
            info=zipfile.ZipInfo(obj.filename)
            info.create_system=3
            info.external_attr=((stat.S_IFLNK|0o777)<<16)
            z.writestr(info,old.read(obj.filename))
    with pytest.raises(BackupError,match='SYMLINK'):verify(changed)


def test_do_not_follow_symlinked_workspace_asset(fixture_client,tmp_path):
    c,root=fixture_client;pid,aid=project_and_import(c)
    asset=next((root/'project_files'/pid/'raw').glob('*.ply'))
    outside=tmp_path/'outside';outside.write_bytes(asset.read_bytes())
    asset.unlink()
    try:asset.symlink_to(outside)
    except OSError:pytest.skip('No symlink support')
    with pytest.raises(BackupError,match='SYMLINK_IN_WORKSPACE'):
        create(root,tmp_path/'bad.s2cbak')


def test_restore_refuses_existing_directory_and_preserves_its_content(fixture_client,tmp_path):
    c,root=fixture_client;pid,aid=project_and_import(c)
    pack=tmp_path/'backup.s2cbak';create(root,pack)
    dest=tmp_path/'existing';dest.mkdir();(dest/'important.txt').write_text('untouched')
    with pytest.raises(BackupError,match='DESTINATION_EXISTS'):restore(pack,dest)
    assert (dest/'important.txt').read_text()=='untouched'
    with pytest.raises(BackupError,match='ARCHIVE_EXISTS'):create(root,pack)


def test_cli_create_verify_restore(fixture_client,tmp_path,capsys):
    c,root=fixture_client;pid,aid=project_and_import(c)
    pack=tmp_path/'backup.s2cbak';dest=tmp_path/'new'
    assert main(['create','--data-dir',str(root),'--archive',str(pack)])==0
    assert main(['verify','--archive',str(pack)])==0
    assert main(['restore','--archive',str(pack),'--data-dir',str(dest)])==0
    assert audit_workspace(dest)['status']=='PASS'
    assert main(['restore','--archive',str(pack),'--data-dir',str(dest)])==2


def test_restore_truncated_zip_refuses_without_touching_target(tmp_path):
    malformed=tmp_path/'truncated.zip';malformed.write_bytes(b'PK'+b'\x00'*30)
    with pytest.raises(BackupError):restore(malformed,tmp_path/'target')
    assert not (tmp_path/'target').exists()


def test_concurrent_backup_to_same_filename_never_overwrites(fixture_client,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    c,root=fixture_client;pid,aid=project_and_import(c)
    target=tmp_path/'same-name.s2cbak'
    def try_create(_):
        try:return create(root,target)['status']
        except BackupError as error:return str(error)
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=list(pool.map(try_create,range(2)))
    assert sorted(statuses)==['ARCHIVE_EXISTS','CREATED'],statuses
    assert verify(target)['projects']==1


def test_stage4_backup_without_registration_table_restores_and_migrates(tmp_path):
    """Backward-compatible S2C-WORKSPACE/1 backup, prior to the 0.5 migration."""
    from scan2cad_recovery.workspace_backup import verify,restore
    from scan2cad_recovery.audit import audit_workspace
    from scan2cad_recovery.api import create_app
    from conftest import ROOT
    older=ROOT/'evidence/workspace_backup_stage4/synthetic_workspace.s2cbak'
    assert verify(older)['projects']==2
    target=tmp_path/'prior_snapshot'
    assert restore(older,target)['status']=='RESTORED'
    assert audit_workspace(target)['status']=='PASS'
    create_app(target,token='M'*48)  # additive SQLite table migration
    assert audit_workspace(target)['status']=='PASS'


def test_encrypted_backup_roundtrip_and_fail_closed_validation(fixture_client, tmp_path):
    c, root = fixture_client
    pid, aid = project_and_import(c)
    enc_pack = tmp_path / 'secure.s2cenc'
    key_phrase = secrets.token_hex(16)
    bad_phrase = secrets.token_hex(16)

    # Create encrypted archive
    record = create(root, enc_pack, passphrase=key_phrase)
    assert record['status'] == 'CREATED'
    assert record['format'] == 'S2C-WORKSPACE/2-ENC'
    assert record['encrypted'] is True
    assert record['projects'] == 1

    # Verify not readable by standard zipfile
    raw_content = enc_pack.read_bytes()
    assert raw_content.startswith(b'S2C-WORKSPACE/2-ENC\n')
    assert not raw_content.startswith(b'PK')
    with pytest.raises(zipfile.BadZipFile):
        with zipfile.ZipFile(enc_pack) as z:
            z.namelist()

    # Verify without passphrase -> fails closed
    with pytest.raises(BackupError, match='PASSPHRASE_REQUIRED'):
        verify(enc_pack)

    # Verify with wrong passphrase -> fails closed
    with pytest.raises(BackupError, match='INVALID_PASSPHRASE_OR_CORRUPT_ARCHIVE'):
        verify(enc_pack, passphrase=bad_phrase)

    # Verify with correct passphrase -> succeeds
    v = verify(enc_pack, passphrase=key_phrase)
    assert v['status'] == 'VERIFIED'
    assert v['format'] == 'S2C-WORKSPACE/2-ENC'
    assert v['encrypted'] is True
    assert v['projects'] == 1

    # Restore with wrong passphrase -> fails closed, destination not created
    bad_dest = tmp_path / 'bad_restored'
    with pytest.raises(BackupError, match='INVALID_PASSPHRASE_OR_CORRUPT_ARCHIVE'):
        restore(enc_pack, bad_dest, passphrase=bad_phrase)
    assert not bad_dest.exists()

    # Restore without passphrase -> fails closed
    with pytest.raises(BackupError, match='PASSPHRASE_REQUIRED'):
        restore(enc_pack, bad_dest)
    assert not bad_dest.exists()

    # Restore with correct passphrase -> succeeds
    good_dest = tmp_path / 'good_restored'
    r = restore(enc_pack, good_dest, passphrase=key_phrase)
    assert r['status'] == 'RESTORED'
    assert r['format'] == 'S2C-WORKSPACE/2-ENC'
    assert r['encrypted'] is True
    assert audit_workspace(good_dest)['status'] == 'PASS'


def test_encrypted_cli_roundtrip(fixture_client, tmp_path):
    c, root = fixture_client
    pid, aid = project_and_import(c)
    enc_pack = tmp_path / 'cli_backup.s2cenc'
    dest = tmp_path / 'cli_restored'
    cli_key = secrets.token_hex(16)
    bad_cli_key = secrets.token_hex(4)

    assert main(['create', '--data-dir', str(root), '--archive', str(enc_pack), '--passphrase', cli_key]) == 0
    assert main(['verify', '--archive', str(enc_pack), '--passphrase', cli_key]) == 0
    assert main(['verify', '--archive', str(enc_pack), '--passphrase', bad_cli_key]) == 2
    assert main(['restore', '--archive', str(enc_pack), '--data-dir', str(dest), '--passphrase', cli_key]) == 0
    assert audit_workspace(dest)['status'] == 'PASS'

