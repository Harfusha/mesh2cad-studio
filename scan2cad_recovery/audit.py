"""Read-only SQLite / immutable Artifact Store integrity audit.

Runs on a *stopped* server or a read-only snapshot for consistent results.
Reports orphan files without deleting them; no automatic recovery guesswork.
"""
from __future__ import annotations
import argparse,hashlib,json,re,sqlite3,sys
from pathlib import Path,PurePosixPath


def audit_workspace(root:Path)->dict:
    root=root.absolute()
    db=root/'project.sqlite'
    errors=[];warnings=[];referenced=set()
    if root.is_symlink() or not db.is_file() or db.is_symlink():
        return {'status':'FAIL','errors':['MISSING_OR_SYMLINKED_DATABASE'],'warnings':[],'verified_files':0}
    try:
        c=sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)
        c.row_factory=sqlite3.Row
        try:
            check=c.execute('PRAGMA integrity_check').fetchone()[0]
            if check!='ok':errors.append('SQLITE_INTEGRITY_FAILED:'+check[:200])
            fk=list(c.execute('PRAGMA foreign_key_check'))
            if fk:errors.append('SQLITE_FOREIGN_KEYS_INVALID')
            projects=c.execute('SELECT count(*) FROM projects').fetchone()[0]
            files=[]
            existing_tables={row['name'] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for kind in ('assets','registrations','proposals','design_proposals','artifacts'):
                if kind=='registrations' and kind not in existing_tables:
                    continue  # Older backups did not contain this additive table.
                for row in c.execute(f'SELECT project_id,relative_path,sha256 FROM {kind}'):
                    files.append((kind,row['project_id'],row['relative_path'],row['sha256']))
        finally:c.close()
    except (sqlite3.Error,OSError) as e:
        return {'status':'FAIL','errors':['INVALID_DATABASE:'+str(e)[:200]],'warnings':[],'verified_files':0}
    validated=0
    allowed=re.compile(r'(?:raw/asset-[a-f0-9]{24}\.(?:ply|obj|stl)|registrations/reg-[a-f0-9]{24}\.json|proposals/proposal-[a-f0-9]{24}\.json|design_proposals/dprop-[a-f0-9]{24}\.json|designs/design-[a-f0-9]{24}/(?:guard\.step|guard\.stl|guard\.py|design\.cad\.json|collision_report\.json|design\.lineage\.json)|cad/cad-[a-f0-9]{24}/(?:model\.step|model\.stl|model\.cad\.json|model\.py|validation\.json|lineage\.json))')
    for kind,pid,rel,digest in files:
        if not re.fullmatch(r'project-[a-f0-9]{24}',pid) or not allowed.fullmatch(rel):
            errors.append('UNSAFE_DB_PATH:'+str(kind));continue
        path=root/'project_files'/pid/rel
        referenced.add(path)
        current=root
        unsafe=False
        for part in path.relative_to(root).parts:
            current=current/part
            if current.is_symlink():unsafe=True;break
        if unsafe:errors.append('SYMLINKED_PATH:'+str(kind));continue
        try:
            if not path.is_file():raise ValueError('MISSING_FILE')
            with path.open('rb') as stream:
                hasher=hashlib.sha256()
                for chunk in iter(lambda:stream.read(1024*1024),b''):hasher.update(chunk)
            if hasher.hexdigest()!=digest:raise ValueError('HASH_MISMATCH')
            validated+=1
        except (OSError,ValueError) as e:errors.append(f'{kind}:{e}')
    assets=root/'project_files'
    if assets.exists():
        for path in assets.rglob('*'):
            if path.is_symlink():errors.append('SYMLINK_IN_PROJECT_FILES');continue
            if path.is_file() and path not in referenced:warnings.append('ORPHAN_FILE:'+str(path.relative_to(root)))
    return {'status':'PASS' if not errors else 'FAIL','project_count':projects,
            'referenced_files':len(files),'verified_files':validated,
            'errors':errors,'warnings':warnings}


def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,required=True);args=p.parse_args(argv)
    result=audit_workspace(args.data_dir)
    print(json.dumps(result,indent=2,ensure_ascii=False))
    return 0 if result['status']=='PASS' else 2

if __name__=='__main__':raise SystemExit(main())
