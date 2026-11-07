"""Token-protected, loopback-only review workflow. Not a full spec-v10 orchestrator."""
from __future__ import annotations
import hashlib,hmac,json,os,secrets,shutil,subprocess,sys,tempfile
from pathlib import Path
from fastapi import FastAPI,HTTPException,Request,Depends,Query
from fastapi.responses import Response,JSONResponse,FileResponse
from starlette.background import BackgroundTask
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from .contracts import ProjectCreate,Calibrate,Analyze,ApprovedPlate,ApprovedSleeve,RebuildPlate,PLATE_PARAMETER_NAMES,SLEEVE_PARAMETER_NAMES,validate_sleeve_dimensions,MultiCalibrate,BackupExport,ConfirmFrame
from .geometry import plate_proposal,GeometryError
from .calibration import multi_reference_scale,ReferenceConflict
from .importers import load_scan,ScanError,MAX_BYTES,sampling_provenance
from .store import Store,Conflict,Corrupt,utc,sha,ident
from .frame_registration import rigid_matrix,registered_document,transform_points,RegistrationError

ROOT=Path(__file__).resolve().parent.parent


def create_app(data_dir:Path,token:str)->FastAPI:
    if len(token)<32:raise ValueError('SESSION_TOKEN_TOO_SHORT')
    store=Store(data_dir)
    app=FastAPI(title='Scan2CAD recovery slice',version='0.6.0')

    @app.middleware('http')
    async def origin_guard(request:Request,call_next):
        origin=request.headers.get('origin')
        # Literal loopback host allowlist, independent of attacker-controlled
        # Origin/Host symmetry, prevents trivial DNS rebinding bypass.
        if request.url.hostname not in ('127.0.0.1','localhost','testserver'):
            return JSONResponse(status_code=403,content={'error':{'code':'HOST_DENIED'}})
        if origin and origin not in ('http://127.0.0.1','http://localhost',
                                    f'http://{request.url.hostname}:{request.url.port}',
                                    f'http://localhost:{request.url.port}'):
            return JSONResponse(status_code=403,content={'error':{'code':'ORIGIN_DENIED'}})
        return await call_next(request)

    def auth(request:Request):
        bearer=request.headers.get('authorization','')
        if not bearer.startswith('Bearer ') or not hmac.compare_digest(bearer[7:],token):
            raise HTTPException(status_code=401,detail={'code':'UNAUTHORIZED'})

    @app.exception_handler(RequestValidationError)
    async def request_invalid(_,exc):
        # Never echo arbitrary raw payload values: NaN/Inf cannot be encoded
        # in strict JSON and untrusted user input does not belong in errors.
        details=[{'path':'.'.join(str(v) for v in error.get('loc',[]))[:160],
                  'type':str(error.get('type','invalid'))[:80]}
                 for error in exc.errors()[:16]]
        return JSONResponse(status_code=422,content={'error':{
            'code':'REQUEST_VALIDATION_FAILED','details':details}})

    @app.exception_handler(Conflict)
    async def conflict(_,exc):return JSONResponse(status_code=409,content={'error':{'code':str(exc)}})
    @app.exception_handler(Corrupt)
    async def corruption(_,exc):return JSONResponse(status_code=409,content={'error':{'code':str(exc)}})
    @app.exception_handler(ReferenceConflict)
    async def reference_conflict(_,exc):
        return JSONResponse(status_code=409,content={'error':{'code':'CALIBRATION_REFERENCE_CONFLICT',
                            'details':exc.report}})
    @app.exception_handler(ScanError)
    async def invalid_scan(_,exc):return JSONResponse(status_code=422,content={'error':{'code':str(exc)}})
    @app.exception_handler(GeometryError)
    async def geometry_error(_,exc):return JSONResponse(status_code=422,content={'error':{'code':str(exc)}})
    from .design_around import DesignError
    @app.exception_handler(DesignError)
    async def design_error(_,exc):return JSONResponse(status_code=422,content={'error':{'code':str(exc)}})
    @app.exception_handler(KeyError)
    async def not_found(_,exc):return JSONResponse(status_code=404,content={'error':{'code':str(exc).strip(chr(39))}})

    @app.get('/health')
    def health():return {'status':'ok'}
    @app.get('/version')
    def version():return {'name':'scan2cad-recovery','version':'0.6.0','product_status':'SOURCE_PREVIEW_NOT_RELEASED'}
    @app.get('/api/v1/projects',dependencies=[Depends(auth)])
    def list_projects():
        with store.connect() as c:return [dict(r) for r in c.execute('SELECT * FROM projects ORDER BY created_at')]
    @app.post('/api/v1/projects',status_code=201,dependencies=[Depends(auth)])
    def create_project(body:ProjectCreate):
        name=body.name.strip()
        if not name:raise HTTPException(422,detail={'code':'EMPTY_PROJECT_NAME'})
        pid=ident('project')
        with store.transaction() as c:
            c.execute('INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)',(pid,name,0,utc()))
            store.event(c,pid,'PROJECT_CREATED',{'name':name})
        return {'id':pid,'name':name,'revision':0}
    @app.get('/api/v1/projects/{pid}',dependencies=[Depends(auth)])
    def project(pid:str):
        with store.connect() as c:return store.project(c,pid)

    @app.post('/api/v1/projects/{pid}/frame/register',status_code=201,dependencies=[Depends(auth)])
    def register_frame(pid:str,body:ConfirmFrame):
        """Review-only human confirmation of SCAN_CALIBRATED -> PART_LOCAL.

        A frame is immutable per imported asset and has no side effects on RAW.
        Reimport the source if you need a changed registration.
        """
        if body.user_confirmed is not True:
            raise Conflict('FRAME_USER_CONFIRMATION_REQUIRED')
        try: matrix=rigid_matrix(body.rotation_deg,body.translation_mm)
        except RegistrationError as exc:
            raise HTTPException(422,detail={'code':str(exc)}) from exc
        with store.transaction() as c:
            store.check(c,pid,body.expected_revision)
            asset=store.row(c,'assets',body.asset_id,pid)
            cal=c.execute('SELECT * FROM calibrations WHERE asset_id=? AND project_id=?',(body.asset_id,pid)).fetchone()
            if cal is None:raise Conflict('CALIBRATION_REQUIRED')
            # Confirmation must never bind a frame to a modified RAW asset.
            store.read_checked(pid,asset['relative_path'],asset['sha256'])
            if c.execute('SELECT 1 FROM registrations WHERE asset_id=?',(body.asset_id,)).fetchone():
                raise Conflict('FRAME_IMMUTABLE_REIMPORT_REQUIRED')
            rid=ident('reg')
            doc={'registration_id':rid,'source_asset_id':body.asset_id,
                 'source_sha256':asset['sha256'],'source_frame_id':'SCAN_CALIBRATED',
                 'target_frame_id':'PART_LOCAL','scale_mm_per_source_unit':float(cal['scale']),
                 'method':'USER_SPECIFIED_XYZ_EULER_V1','rotation_deg':list(body.rotation_deg),
                 'translation_mm':list(body.translation_mm),'matrix':matrix,
                 'reference_id':body.reference_id,'status':'USER_CONFIRMED',
                 'revision':body.expected_revision+1,'source':'USER_DEFINED',
                 'uncertainty':{'status':'UNKNOWN','reason':'NO_INDEPENDENT_REGISTRATION'},
                 'warnings':['NOT_INDEPENDENTLY_REGISTERED','NO_OBSERVABILITY_MAP']}
            content=(json.dumps(doc,sort_keys=True,allow_nan=False)+'\n').encode('utf-8')
            rel=f'registrations/{rid}.json'
            digest=store.publish(pid,rel,content)
            try:
                c.execute('INSERT INTO registrations(asset_id,id,project_id,relative_path,sha256,source_sha256,scale,reference_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                          (body.asset_id,rid,pid,rel,digest,asset['sha256'],float(cal['scale']),body.reference_id,utc()))
                revision=store.bump(c,pid,body.expected_revision)
                store.event(c,pid,'PART_LOCAL_FRAME_USER_CONFIRMED',{'registration_id':rid,'asset_id':body.asset_id,
                            'sha256':digest,'reference_id':body.reference_id,'revision':revision})
            except BaseException:
                store.path(pid,rel).unlink(missing_ok=True)
                raise
        return {**doc,'sha256':digest,'revision':revision}

    @app.get('/api/v1/projects/{pid}/frame/{asset_id}',dependencies=[Depends(auth)])
    def registration_detail(pid:str,asset_id:str):
        with store.connect() as c:
            asset=store.row(c,'assets',asset_id,pid)
            cal=c.execute('SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?',(asset_id,pid)).fetchone()
            if cal is None:raise Conflict('CALIBRATION_REQUIRED')
            doc,digest=registered_document(store,c,pid,asset_id,asset['sha256'],float(cal['scale']))
        return {'status':'NOT_REGISTERED','asset_id':asset_id} if doc is None else {**doc,'sha256':digest}

    @app.get('/api/v1/projects/{pid}/assets',dependencies=[Depends(auth)])
    def list_assets(pid:str):
        with store.connect() as c:
            store.project(c,pid)
            return [{'asset_id':r['id'],'original_name':r['original_name'],
                     'sha256':r['sha256'],'kind':r['kind'],
                     'calibrated':r['calibrated'] is not None} for r in
                 c.execute('SELECT a.*,cal.asset_id AS calibrated FROM assets a LEFT JOIN calibrations cal ON a.id=cal.asset_id WHERE a.project_id=? ORDER BY a.created_at,a.id',(pid,))]

    @app.get('/api/v1/projects/{pid}/proposals',dependencies=[Depends(auth)])
    def list_proposals(pid:str,asset_id:str):
        with store.connect() as c:
            store.project(c,pid)
            store.row(c,'assets',asset_id,pid)
            proposals=c.execute('SELECT * FROM proposals WHERE project_id=? AND asset_id=? ORDER BY created_at,id DESC LIMIT 15',(pid,asset_id)).fetchall()
            return [{**json.loads(store.read_checked(pid,p['relative_path'],p['sha256'])),
                     'sha256':p['sha256']} for p in proposals]

    @app.get('/api/v1/projects/{pid}/cad/candidates',dependencies=[Depends(auth)])
    def list_candidates(pid:str):
        with store.connect() as c:
            store.project(c,pid)
            rows=c.execute("SELECT * FROM artifacts WHERE project_id=? AND candidate_id LIKE 'cad-%' ORDER BY created_at,id",(pid,)).fetchall()
            items={}
            for r in rows:
                cand=items.setdefault(r['candidate_id'],{'candidate_id':r['candidate_id'],'artifacts':{}})
                cand['artifacts'][r['kind']]={'id':r['id'],'sha256':r['sha256'],
                    'url':f'/api/v1/projects/{pid}/artifacts/{r["id"]}'}
            return list(items.values())

    @app.post('/api/v1/projects/{pid}/upload',status_code=201,dependencies=[Depends(auth)])
    async def upload(pid:str,request:Request,expected_revision:int=Query(ge=0),filename:str='scan.ply'):
        import re
        if not re.fullmatch(r'[\w. -]{1,100}',filename) or filename in ('.','..'):
            raise HTTPException(422,detail={'code':'UNSAFE_FILENAME'})
        kind=filename.rsplit('.',1)[-1].lower()
        if kind not in ('ply','obj','stl'):raise HTTPException(422,detail={'code':'UNSUPPORTED_SCAN_TYPE'})
        raw=b''
        async for chunk in request.stream():
            raw+=chunk
            if len(raw)>MAX_BYTES:raise HTTPException(413,detail={'code':'FILE_SIZE_LIMIT'})
        if not raw:raise HTTPException(422,detail={'code':'EMPTY_SCAN'})
        # Validate before publication without ever accepting a user-chosen path.
        with tempfile.TemporaryDirectory(prefix='scan2cad-import-') as tmp:
            tmp_path=Path(tmp)/('input.'+kind);tmp_path.write_bytes(raw)
            pts=load_scan(tmp_path,kind)
        asset_id=ident('asset');relative=f'raw/{asset_id}.{kind}'
        with store.transaction() as c:
            store.check(c,pid,expected_revision)
            digest=store.publish(pid,relative,raw)
            try:
                c.execute('INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)',
                          (asset_id,pid,kind,relative,digest,filename,utc()))
                revision=store.bump(c,pid,expected_revision)
                store.event(c,pid,'SCAN_IMPORTED',{'asset_id':asset_id,'sha256':digest,'point_count':len(pts)})
            except BaseException:
                store.path(pid,relative).unlink(missing_ok=True);raise
        return {'asset_id':asset_id,'sha256':digest,'point_count':len(pts),'revision':revision}

    @app.get('/api/v1/projects/{pid}/assets/{aid}/preview',dependencies=[Depends(auth)])
    def scan_viewer_preview(pid:str,aid:str,max_points:int=Query(default=2500,ge=100,le=5000)):
        """Server-bounded viewer sample; never claims measurement completeness."""
        with store.connect() as c:
            item=store.row(c,'assets',aid,pid)
            cal=c.execute('SELECT scale FROM calibrations WHERE project_id=? AND asset_id=?',(pid,aid)).fetchone()
            raw=store.read_checked(pid,item['relative_path'],item['sha256'])
            reg,digest=(registered_document(store,c,pid,aid,item['sha256'],float(cal['scale']))
                 if cal is not None else (None,None))
        scale=float(cal['scale']) if cal else 1.
        with tempfile.TemporaryDirectory(prefix='scan2cad-preview-') as tmp:
            source=Path(tmp)/('scan.'+item['kind']);source.write_bytes(raw)
            output=Path(tmp)/'preview.json'
            env={k:v for k,v in os.environ.items() if k.lower() in
                 ('path','home','userprofile','systemroot','windir','tmp','temp','ld_library_path','virtual_env')}
            env['PYTHONPATH']=str(ROOT)
            cmd=[sys.executable,'-m','scan2cad_recovery.preview_worker',
                 '--source',str(source),'--kind',item['kind'],'--scale',str(scale),
                 '--max-points',str(max_points),'--output',str(output)]
            if reg is not None:
                reg_file=Path(tmp)/'registration.json'
                reg_file.write_text(json.dumps(reg),encoding='utf-8')
                cmd.extend(['--registration',str(reg_file)])
            try:
                result=subprocess.run(cmd,cwd=str(ROOT),env=env,capture_output=True,text=True,timeout=35)
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(504,detail={'code':'VIEWER_PREVIEW_TIMEOUT'}) from exc
            if result.returncode!=0 or not output.is_file() or output.stat().st_size>600_000:
                raise HTTPException(422,detail={'code':'VIEWER_PREVIEW_REFUSED'})
            try:doc=json.loads(output.read_text(encoding='utf-8'))
            except (ValueError,UnicodeError) as exc:
                raise HTTPException(502,detail={'code':'VIEWER_PREVIEW_INVALID'}) from exc
            if (doc.get('status')!='PREVIEW_ONLY' or doc.get('display_point_count',0)>max_points or
                    len(doc.get('display_points',[]))!=doc.get('display_point_count')):
                raise HTTPException(502,detail={'code':'VIEWER_PREVIEW_INVALID'})
        return {**doc,'source_sha256':item['sha256'],
            'frame_id':'PART_LOCAL' if reg else ('SCAN_CALIBRATED' if cal else 'SCAN_RAW'),
            'registration_sha256':digest,
            'units':'mm' if cal else 'source_units',
            'scale_mm_per_source_unit':scale if cal else None}

    @app.post('/api/v1/projects/{pid}/calibrate',dependencies=[Depends(auth)])
    def calibrate(pid:str,body:Calibrate):
        if not body.user_confirmed:raise Conflict('CALIBRATION_CONFIRMATION_REQUIRED')
        with store.transaction() as c:
            store.check(c,pid,body.expected_revision)
            store.row(c,'assets',body.asset_id,pid)
            existing=c.execute('SELECT 1 FROM calibrations WHERE asset_id=?',(body.asset_id,)).fetchone()
            if existing:raise Conflict('CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED')
            evidence={'status':'USER_CONFIRMED','method':'USER_DIRECT_SCALE',
                      'scale_mm_per_source_unit':body.scale_mm_per_source_unit,
                      'calibration_reference':body.reference_id,
                      'uncertainty':{'status':'UNKNOWN'},
                      'warnings':['SINGLE_SCALE_NO_INDEPENDENT_CONSISTENCY_CHECK']}
            c.execute('INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)',
                (body.asset_id,pid,body.scale_mm_per_source_unit,body.reference_id,utc(),
                 json.dumps(evidence,sort_keys=True,allow_nan=False)))
            revision=store.bump(c,pid,body.expected_revision)
            store.event(c,pid,'SCALE_CONFIRMED',{'asset_id':body.asset_id,'reference_id':body.reference_id,'scale':body.scale_mm_per_source_unit})
        return {'status':'USER_CONFIRMED','revision':revision}

    @app.post('/api/v1/projects/{pid}/calibrate/references',dependencies=[Depends(auth)])
    def calibrate_references(pid:str,body:MultiCalibrate):
        if not body.user_confirmed:raise Conflict('CALIBRATION_CONFIRMATION_REQUIRED')
        # Diagnose conflicting references before any permanent data mutation.
        try: report=multi_reference_scale(body.references)
        except ValueError as exc:
            if isinstance(exc,ReferenceConflict):raise
            raise HTTPException(422,detail={'code':str(exc)}) from exc
        report['calibration_reference']=body.reference_id
        with store.transaction() as c:
            store.check(c,pid,body.expected_revision)
            store.row(c,'assets',body.asset_id,pid)
            if c.execute('SELECT 1 FROM calibrations WHERE asset_id=?',(body.asset_id,)).fetchone():
                raise Conflict('CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED')
            c.execute('INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)',
                (body.asset_id,pid,report['scale_mm_per_source_unit'],body.reference_id,utc(),
                 json.dumps(report,sort_keys=True,allow_nan=False)))
            revision=store.bump(c,pid,body.expected_revision)
            store.event(c,pid,'SCALE_CONFIRMED',{'asset_id':body.asset_id,
                'reference_id':body.reference_id,'scale':report['scale_mm_per_source_unit'],
                'method':'WEIGHTED_MULTI_DISTANCE_V1','reference_measurement_ids':report['reference_measurement_ids']})
        return {**report,'revision':revision}

    @app.get('/api/v1/projects/{pid}/calibration/{asset_id}',dependencies=[Depends(auth)])
    def calibration_detail(pid:str,asset_id:str):
        with store.connect() as c:
            store.row(c,'assets',asset_id,pid)
            row=c.execute('SELECT * FROM calibrations WHERE asset_id=? AND project_id=?',(asset_id,pid)).fetchone()
            if row is None:raise KeyError('CALIBRATION_NOT_FOUND')
            try: report=json.loads(row['evidence_json'])
            except (ValueError,TypeError) as exc:raise Corrupt('CALIBRATION_EVIDENCE_CORRUPT') from exc
            if not isinstance(report,dict):raise Corrupt('CALIBRATION_EVIDENCE_CORRUPT')
            if report.get('method')=='USER_DIRECT_SCALE' and 'scale_mm_per_source_unit' not in report:
                report['scale_mm_per_source_unit']=row['scale']
            if (not isinstance(report.get('scale_mm_per_source_unit'),(float,int)) or
                not __import__('math').isfinite(report['scale_mm_per_source_unit'])):
                raise Corrupt('CALIBRATION_EVIDENCE_CORRUPT')
            if abs(report['scale_mm_per_source_unit']-row['scale'])>1e-10:
                raise Corrupt('CALIBRATION_SCALE_MISMATCH')
            return report

    def measured(pid,asset_id,expected_revision,family):
        # Never hold an SQLite writer lock during mesh import, geometry fitting
        # or a potentially slow/untrusted source scan. The final transaction
        # rechecks CAS and immutable source/calibration/registration evidence.
        with store.connect() as c:
            store.check(c,pid,expected_revision)
            asset=store.row(c,'assets',asset_id,pid)
            cal=c.execute('SELECT * FROM calibrations WHERE asset_id=? AND project_id=?',(asset_id,pid)).fetchone()
            if cal is None:raise Conflict('CALIBRATION_REQUIRED')
            raw=store.read_checked(pid,asset['relative_path'],asset['sha256'])
            reg,reg_digest=registered_document(store,c,pid,asset_id,asset['sha256'],float(cal['scale']))
            if family=='COAXIAL_THROUGH_BORE_SLEEVE' and reg is None:
                raise Conflict('SLEEVE_PART_FRAME_CONFIRMATION_REQUIRED')
            snapshot={'source_sha256':asset['sha256'],'scale_mm_per_source_unit':float(cal['scale']),
                      'calibration_reference':cal['reference_id'],'registration_sha256':reg_digest}
        with tempfile.TemporaryDirectory(prefix='scan2cad-analysis-') as tmp:
            staging=Path(tmp);source=staging/('scan.'+asset['kind']);source.write_bytes(raw)
            output=staging/'proposal.json'
            cmd=[sys.executable,'-m','scan2cad_recovery.analysis_worker',
                 '--source',str(source),'--kind',asset['kind'],
                 '--scale',str(snapshot['scale_mm_per_source_unit']),
                 '--output',str(output),'--family',family]
            if reg is not None:
                frame=staging/'registration.json';frame.write_text(json.dumps(reg),encoding='utf-8')
                cmd.extend(['--registration',str(frame)])
            env={k:v for k,v in os.environ.items() if k.lower() in
                 ('path','home','userprofile','systemroot','windir','tmp','temp','ld_library_path','virtual_env')}
            env['PYTHONPATH']=str(ROOT)
            try:
                result=subprocess.run(cmd,cwd=str(ROOT),env=env,capture_output=True,text=True,timeout=35)
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(504,detail={'code':'ANALYSIS_WORKER_TIMEOUT'}) from exc
            if result.returncode!=0:
                raise HTTPException(422,detail={'code':'GEOMETRY_WORKER_REFUSED','message':result.stdout[-400:]})
            if not output.is_file() or output.stat().st_size>100_000:
                raise HTTPException(502,detail={'code':'GEOMETRY_WORKER_OUTPUT_INVALID'})
            try:proposal=json.loads(output.read_text(encoding='utf-8'))
            except (ValueError,UnicodeError) as exc:
                raise HTTPException(502,detail={'code':'GEOMETRY_WORKER_JSON_INVALID'}) from exc
            if (proposal.get('status')!='REVIEW_REQUIRED' or proposal.get('family')!=family or
                proposal.get('source_frame_id')!=('PART_LOCAL' if reg else 'SCAN_CALIBRATED') or
                set(proposal.get('parameters',{}))!=
                  (SLEEVE_PARAMETER_NAMES if family=='COAXIAL_THROUGH_BORE_SLEEVE' else PLATE_PARAMETER_NAMES)):
                raise HTTPException(502,detail={'code':'GEOMETRY_WORKER_SEMANTICS_INVALID'})
        return {**proposal,**snapshot}

    @app.post('/api/v1/projects/{pid}/analyze',status_code=201,dependencies=[Depends(auth)])
    def analyze(pid:str,body:Analyze):
        measurement=measured(pid,body.asset_id,body.expected_revision,body.family)
        proposal_id=ident('proposal')
        data={'proposal_id':proposal_id,'source_asset_id':body.asset_id,**measurement}
        raw=(json.dumps(data,sort_keys=True,allow_nan=False)+'\n').encode()
        relative=f'proposals/{proposal_id}.json'
        with store.transaction() as c:
            store.check(c,pid,body.expected_revision)
            asset=store.row(c,'assets',body.asset_id,pid)
            cal=c.execute('SELECT * FROM calibrations WHERE asset_id=? AND project_id=?',(body.asset_id,pid)).fetchone()
            if (asset['sha256']!=measurement['source_sha256'] or cal is None or
                cal['scale']!=measurement['scale_mm_per_source_unit'] or
                cal['reference_id']!=measurement['calibration_reference']):
                raise Conflict('SOURCE_OR_CALIBRATION_CHANGED_DURING_ANALYSIS')
            reg_sha=registered_document(store,c,pid,body.asset_id,asset['sha256'],float(cal['scale']))[1]
            if reg_sha!=measurement['registration_sha256']:
                raise Conflict('FRAME_CHANGED_DURING_ANALYSIS')
            # Verify source hash again: external modification could have occurred
            # while the isolated worker was running.
            store.read_checked(pid,asset['relative_path'],asset['sha256'])
            digest=store.publish(pid,relative,raw)
            try:
                c.execute('INSERT INTO proposals(id,project_id,asset_id,relative_path,sha256,source_sha256,scale,created_at) VALUES(?,?,?,?,?,?,?,?)',
                    (proposal_id,pid,body.asset_id,relative,digest,measurement['source_sha256'],measurement['scale_mm_per_source_unit'],utc()))
                revision=store.bump(c,pid,body.expected_revision)
                store.event(c,pid,'CAD_PROPOSAL_CREATED',{'proposal_id':proposal_id,'asset_id':body.asset_id,
                    'status':'REVIEW_REQUIRED','frame_id':measurement['source_frame_id']})
            except BaseException:
                store.path(pid,relative).unlink(missing_ok=True);raise
        return {**data,'sha256':digest,'revision':revision}

    def candidate_documents(c,pid,candidate_id):
        # A candidate is six immutable files, including the lineage. Fail
        # closed for legacy candidates lacking explicit root provenance.
        import re
        if not re.fullmatch(r'cad-[a-f0-9]{24}',candidate_id):
            raise KeyError('CANDIDATE_NOT_FOUND')
        rows=c.execute('SELECT * FROM artifacts WHERE project_id=? AND candidate_id=?',
                       (pid,candidate_id)).fetchall()
        kinds={r['kind']:r for r in rows}
        expected={'model.step','model.stl','model.cad.json','model.py','validation.json','lineage.json'}
        if not rows:raise KeyError('CANDIDATE_NOT_FOUND')
        if set(kinds)!=expected or len(rows)!=len(expected):
            raise Corrupt('CANDIDATE_ARTIFACTS_INCOMPLETE')
        docs={}
        for k in sorted(expected):
            raw=store.read_checked(pid,kinds[k]['relative_path'],kinds[k]['sha256'])
            if k in ('model.cad.json','validation.json','lineage.json'):
                try: docs[k]=json.loads(raw)
                except ValueError as exc:raise Corrupt('CANDIDATE_JSON_CORRUPT') from exc
        lineage=docs['lineage.json']
        ir_family=docs['model.cad.json'].get('family','PLATE_FOUR_HOLES')
        if ir_family not in ('PLATE_FOUR_HOLES','COAXIAL_THROUGH_BORE_SLEEVE') or \
           lineage.get('family','PLATE_FOUR_HOLES')!=ir_family:
            raise Corrupt('CAD_CANDIDATE_FAMILY_INTEGRITY')
        if (lineage.get('candidate_id')!=candidate_id or
            lineage.get('status')!='USER_CONFIRMED' or
            lineage.get('schema_version')!=1):
            raise Corrupt('CANDIDATE_PROVENANCE_MISMATCH')
        return kinds,docs

    def run_cad(pid,expected_revision,params,lineage):
        # Run native CAD only in a separate bounded subprocess. Every
        # authorization and DB reference has been checked by the caller.
        candidate_id=ident('cad')
        report={**lineage,'candidate_id':candidate_id,'status':'USER_CONFIRMED',
                'schema_version':1,'validation_status':'INSUFFICIENT_DATA'}
        with tempfile.TemporaryDirectory(prefix='scan2cad-cad-') as tmp:
            stage=Path(tmp);payload=stage/'parameters.json';payload.write_text(json.dumps(params))
            cmd=[sys.executable,'-m','scan2cad_recovery.cad_worker','--params',str(payload),'--output',str(stage/'output'),'--family',report.get('family','PLATE_FOUR_HOLES')]
            env={k:v for k,v in os.environ.items() if k.lower() in ('path','home','userprofile','systemroot','windir','tmp','temp','ld_library_path','virtual_env')}
            env['PYTHONPATH']=str(ROOT)
            try:
                run=subprocess.run(cmd,cwd=str(ROOT),env=env,capture_output=True,text=True,timeout=75)
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(504,detail={'code':'CAD_WORKER_TIMEOUT'}) from exc
            if run.returncode!=0:raise HTTPException(422,detail={'code':'CAD_WORKER_REFUSED','message':run.stdout[-600:]})
            output=stage/'output'
            names=('model.step','model.stl','model.cad.json','model.py','validation.json')
            if any(not (output/name).is_file() or (output/name).stat().st_size>10_000_000 for name in names):
                raise HTTPException(502,detail={'code':'CAD_OUTPUT_INCOMPLETE'})
            blobs={name:(output/name).read_bytes() for name in names}
            try:
                validation=json.loads(blobs['validation.json'])
                worker_ir=json.loads(blobs['model.cad.json'])
            except ValueError as exc:raise HTTPException(502,detail={'code':'CAD_WORKER_INVALID_JSON'}) from exc
            if (validation.get('status')!='INSUFFICIENT_DATA' or not validation.get('step_roundtrip') or
                set(worker_ir.get('parameters',{}))!=(SLEEVE_PARAMETER_NAMES if report.get('family')=='COAXIAL_THROUGH_BORE_SLEEVE' else PLATE_PARAMETER_NAMES) or
                (report.get('family')=='COAXIAL_THROUGH_BORE_SLEEVE' and worker_ir.get('family')!='COAXIAL_THROUGH_BORE_SLEEVE') or
                any(abs(worker_ir['parameters'][name]['value']-value)>1e-7 for name,value in params.items())):
                raise HTTPException(502,detail={'code':'CAD_WORKER_RESULT_MISMATCH'})
            blobs['lineage.json']=(json.dumps(report,sort_keys=True,allow_nan=False,indent=2)+'\n').encode()
            with store.transaction() as c:
                store.check(c,pid,expected_revision)
                proposal=store.row(c,'proposals',report['proposal_id'],pid)
                if proposal['sha256']!=report['proposal_sha256'] or proposal['source_sha256']!=report['source_sha256']:
                    raise Conflict('CAD_PROPOSAL_STALE')
                saved_proposal=json.loads(store.read_checked(pid,proposal['relative_path'],proposal['sha256']))
                if (saved_proposal.get('family')!=report.get('family','PLATE_FOUR_HOLES') or
                    saved_proposal.get('source_asset_id')!=report['source_asset_id']):
                    raise Conflict('CAD_FAMILY_OR_SOURCE_PROPOSAL_MISMATCH')
                source=store.row(c,'assets',report['source_asset_id'],pid)
                store.read_checked(pid,source['relative_path'],source['sha256'])
                cal=c.execute('SELECT scale FROM calibrations WHERE asset_id=?',(report['source_asset_id'],)).fetchone()
                active_reg=registered_document(store,c,pid,report['source_asset_id'],source['sha256'],float(cal['scale']))[1]
                if report.get('registration_sha256')!=active_reg:raise Conflict('CAD_PROPOSAL_FRAME_STALE')
                # CAS + immutable parent. Validation of ALL parent files
                # prevents a modified source candidate from being used.
                if report.get('parent_candidate_id'):
                    parent,_=candidate_documents(c,pid,report['parent_candidate_id'])
                    if parent['lineage.json']['sha256']!=report['parent_lineage_sha256']:
                        raise Conflict('CAD_PARENT_STALE')
                data={};written=[]
                try:
                    for name,raw in blobs.items():
                        artifact_id=ident('artifact');rel=f'cad/{candidate_id}/{name}'
                        digest=store.publish(pid,rel,raw);written.append(rel)
                        c.execute('INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)',
                                  (artifact_id,pid,candidate_id,name,rel,digest,utc()))
                        data[name]={'id':artifact_id,'sha256':digest,'url':f'/api/v1/projects/{pid}/artifacts/{artifact_id}'}
                    revision=store.bump(c,pid,expected_revision)
                    if report.get('parent_candidate_id'):
                        store.event(c,pid,'CAD_REBUILT',{'candidate_id':candidate_id,
                            'parent_candidate_id':report['parent_candidate_id'],
                            'proposal_id':report['proposal_id'],'changed_parameters':report['changed_parameters'],
                            'validation_status':validation['status']})
                    else:
                        store.event(c,pid,'CAD_APPROVED_AND_BUILT',{'candidate_id':candidate_id,
                            'proposal_id':report['proposal_id'],
                            'edited_parameters':report['changed_parameters'],
                            'validation_status':validation['status']})
                except BaseException:
                    for path in written:store.path(pid,path).unlink(missing_ok=True)
                    raise
        return {'candidate_id':candidate_id,'parent_candidate_id':report.get('parent_candidate_id'),
                'artifacts':data,'validation':validation,'revision':revision,
                'status':'CAD_BUILT_REVIEW_REQUIRES_INDEPENDENT_OBSERVABILITY'}

    @app.post('/api/v1/projects/{pid}/cad/build',status_code=201,dependencies=[Depends(auth)])
    def build(pid:str,body:ApprovedPlate):
        if not body.user_confirmed:raise Conflict('CAD_CONFIRMATION_REQUIRED')
        with store.connect() as c:
            store.check(c,pid,body.expected_revision)
            doc=store.row(c,'proposals',body.proposal_id,pid)
            if doc['asset_id']!=body.asset_id:raise Conflict('PROPOSAL_ASSET_MISMATCH')
            proposed=json.loads(store.read_checked(pid,doc['relative_path'],doc['sha256']))
            if proposed.get('family')!='PLATE_FOUR_HOLES':raise Conflict('CAD_FAMILY_MISMATCH')
            asset=store.row(c,'assets',body.asset_id,pid)
            if asset['sha256']!=doc['source_sha256']:raise Conflict('SOURCE_HASH_CHANGED')
            cal=c.execute('SELECT scale FROM calibrations WHERE asset_id=?',(body.asset_id,)).fetchone()
            reg_digest=registered_document(store,c,pid,body.asset_id,asset['sha256'],float(cal['scale']))[1]
            if proposed.get('registration_sha256')!=reg_digest:
                raise Conflict('PROPOSAL_FRAME_CHANGED')
        params=body.model_dump(exclude={'expected_revision','asset_id','proposal_id','user_confirmed'})
        lineage={'proposal_id':body.proposal_id,'proposal_sha256':doc['sha256'],
                 'source_asset_id':body.asset_id,'source_sha256':doc['source_sha256'],
                 'registration_sha256':proposed.get('registration_sha256'),
                 'parent_candidate_id':None,'changed_parameters':{
                     k:v for k,v in params.items() if abs(v-proposed['parameters'][k])>1e-8},
                 'relocked_parameters':sorted(params)}
        return run_cad(pid,body.expected_revision,params,lineage)

    @app.post('/api/v1/projects/{pid}/cad/build/sleeve',status_code=201,dependencies=[Depends(auth)])
    def build_sleeve_cad(pid:str,body:ApprovedSleeve):
        if body.user_confirmed is not True:raise Conflict('CAD_CONFIRMATION_REQUIRED')
        with store.connect() as c:
            store.check(c,pid,body.expected_revision)
            doc=store.row(c,'proposals',body.proposal_id,pid)
            if doc['asset_id']!=body.asset_id:raise Conflict('PROPOSAL_ASSET_MISMATCH')
            proposed=json.loads(store.read_checked(pid,doc['relative_path'],doc['sha256']))
            if proposed.get('family')!='COAXIAL_THROUGH_BORE_SLEEVE':raise Conflict('CAD_FAMILY_MISMATCH')
            asset=store.row(c,'assets',body.asset_id,pid)
            if asset['sha256']!=doc['source_sha256']:raise Conflict('SOURCE_HASH_CHANGED')
            cal=c.execute('SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?',(body.asset_id,pid)).fetchone()
            if cal is None:raise Conflict('CALIBRATION_REQUIRED')
            reg_digest=registered_document(store,c,pid,body.asset_id,asset['sha256'],float(cal['scale']))[1]
            if reg_digest is None or proposed.get('registration_sha256')!=reg_digest:
                raise Conflict('SLEEVE_PROPOSAL_FRAME_CHANGED')
        params=body.model_dump(exclude={'expected_revision','asset_id','proposal_id','user_confirmed'})
        # Worker checks bore < outer and nonzero remaining wall; the API
        # rejects the same invalid topology before any native process runs.
        try:validate_sleeve_dimensions(params)
        except ValueError as exc:raise HTTPException(422,detail={'code':str(exc)}) from exc
        lineage={'proposal_id':body.proposal_id,'proposal_sha256':doc['sha256'],
                 'source_asset_id':body.asset_id,'source_sha256':doc['source_sha256'],
                 'registration_sha256':reg_digest,'family':'COAXIAL_THROUGH_BORE_SLEEVE',
                 'parent_candidate_id':None,
                 'changed_parameters':{k:v for k,v in params.items() if abs(v-proposed['parameters'][k])>1e-8},
                 'relocked_parameters':sorted(params)}
        return run_cad(pid,body.expected_revision,params,lineage)

    @app.get('/api/v1/projects/{pid}/cad/candidates/{candidate_id}',dependencies=[Depends(auth)])
    def candidate_detail(pid:str,candidate_id:str):
        with store.connect() as c:
            store.project(c,pid)
            kinds,docs=candidate_documents(c,pid,candidate_id)
        return {'candidate_id':candidate_id,'lineage':docs['lineage.json'],
                'cad_ir':docs['model.cad.json'],'validation':docs['validation.json'],
                'artifacts':{k:{'id':r['id'],'sha256':r['sha256'],
                        'url':f'/api/v1/projects/{pid}/artifacts/{r["id"]}'}
                        for k,r in kinds.items()}}

    @app.post('/api/v1/projects/{pid}/cad/candidates/{candidate_id}/rebuild',status_code=201,dependencies=[Depends(auth)])
    def rebuild(pid:str,candidate_id:str,body:RebuildPlate):
        if not body.user_confirmed:raise Conflict('CAD_CONFIRMATION_REQUIRED')
        with store.connect() as c:
            store.check(c,pid,body.expected_revision)
            kinds,docs=candidate_documents(c,pid,candidate_id)
            ir=docs['model.cad.json'];previous=docs['lineage.json']
            proposal=store.row(c,'proposals',previous['proposal_id'],pid)
            if proposal['sha256']!=previous['proposal_sha256']:
                raise Conflict('CAD_PROPOSAL_STALE')
            asset=store.row(c,'assets',previous['source_asset_id'],pid)
            if asset['sha256']!=previous['source_sha256']:
                raise Conflict('SOURCE_HASH_CHANGED')
            cal=c.execute('SELECT scale FROM calibrations WHERE asset_id=?',(previous['source_asset_id'],)).fetchone()
            active=registered_document(store,c,pid,previous['source_asset_id'],asset['sha256'],float(cal['scale']))[1]
            if previous.get('registration_sha256')!=active:raise Conflict('CAD_PROPOSAL_FRAME_STALE')
        prev_params=ir.get('parameters',{})
        family=ir.get('family','PLATE_FOUR_HOLES')
        allowed=SLEEVE_PARAMETER_NAMES if family=='COAXIAL_THROUGH_BORE_SLEEVE' else PLATE_PARAMETER_NAMES
        if family not in ('PLATE_FOUR_HOLES','COAXIAL_THROUGH_BORE_SLEEVE') or set(prev_params)!=allowed:
            raise Corrupt('CAD_IR_PARAMETER_MISMATCH')
        if set(body.changes)-allowed or set(body.unlock_parameters)-allowed:
            raise Conflict('REBUILD_FAMILY_PARAMETER_MISMATCH')
        values={k:v['value'] for k,v in prev_params.items()}
        if any(not isinstance(v,(float,int)) or not 0<v<=10_000 for v in values.values()):
            raise Corrupt('INVALID_STORED_CAD_PARAMETERS')
        changes={k:v for k,v in body.changes.items() if abs(v-values[k])>1e-8}
        if not changes:raise Conflict('NO_PARAMETER_CHANGE')
        # Editing a locked dimension requires an explicit unlock decision.
        locked={k for k in changes if prev_params[k].get('locked')}
        if set(body.unlock_parameters)!=locked:
            raise Conflict('LOCKED_PARAMETERS_REQUIRE_EXPLICIT_UNLOCK')
        updated={**values,**changes}
        lineage={'proposal_id':previous['proposal_id'],
                 'proposal_sha256':previous['proposal_sha256'],
                 'source_asset_id':previous['source_asset_id'],
                 'source_sha256':previous['source_sha256'],
                 'registration_sha256':previous.get('registration_sha256'),
                 'parent_candidate_id':candidate_id,'family':family,
                 'parent_lineage_sha256':kinds['lineage.json']['sha256'],
                 'changed_parameters':changes,
                 'relocked_parameters':sorted(updated)}
        return run_cad(pid,body.expected_revision,updated,lineage)

    @app.get('/api/v1/projects/{pid}/artifacts/{aid}',dependencies=[Depends(auth)])
    def artifact(pid:str,aid:str):
        with store.connect() as c:row=store.row(c,'artifacts',aid,pid)
        content=store.read_checked(pid,row['relative_path'],row['sha256'])
        # Serve exactly the checked snapshot, never reopen a mutable path after
        # the hash check (TOCTOU). Sizes are bounded by the worker protocol.
        from urllib.parse import quote
        mime='application/octet-stream'
        if row['kind'].endswith('.json'):mime='application/json'
        elif row['kind'].endswith('.py'):mime='text/x-python'
        return Response(content=content,media_type=mime,headers={
            'X-Content-SHA256':row['sha256'],
            'Content-Disposition':f'attachment; filename="{row["kind"]}"',
            'Cache-Control':'no-store'})
    @app.get('/api/v1/projects/{pid}/events',dependencies=[Depends(auth)])
    def events(pid:str):
        with store.connect() as c:
            store.project(c,pid)
            return [{'sequence':r['sequence'],'type':r['type'],'detail':json.loads(r['payload'])} for r in
                    c.execute('SELECT * FROM events WHERE project_id=? ORDER BY sequence',(pid,))]
    from .design_api import install_routes
    install_routes(app,store,auth)
    @app.post('/api/v1/workspace/backup',dependencies=[Depends(auth)])
    def workspace_backup_export(body:BackupExport):
        """Explicit opt-in download; no restore endpoint for a running DB."""
        if body.acknowledge_unencrypted is not True:
            raise HTTPException(409,detail={'code':'BACKUP_UNENCRYPTED_ACK_REQUIRED'})
        from .workspace_backup import create,BackupError
        out=Path(tempfile.mkdtemp(prefix='s2c-workspace-download-'))
        archive=out/'scan2cad-workspace.s2cbak'
        try:
            create(store.root,archive)
        except (BackupError,OSError) as exc:
            shutil.rmtree(out,ignore_errors=True)
            raise HTTPException(409,detail={'code':'BACKUP_REFUSED','reason':str(exc)}) from exc
        return FileResponse(archive,media_type='application/octet-stream',
            filename='scan2cad-workspace.s2cbak',
            headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'},
            background=BackgroundTask(shutil.rmtree,out,ignore_errors=True))

    app.mount('/studio',StaticFiles(directory=ROOT/'web',html=True),name='studio')
    return app
