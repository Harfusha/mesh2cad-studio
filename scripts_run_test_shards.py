"""Reproducible sharded test runner for long CadQuery/Chromium suite.

Each test file gets a fresh subprocess; timeout is a failure, never counted
as a passing test. Results are immutable evidence after a completed run.
"""
import json,os,re,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'evidence'/'testing_stage4_full';OUT.mkdir(parents=True,exist_ok=True)
files=sorted((ROOT/'tests').glob('test_*.py'))
results=[]
for item in files:
    start=time.monotonic()
    try:
        p=subprocess.run([sys.executable,'-m','pytest','-q',str(item.relative_to(ROOT))],
                         cwd=ROOT,env=dict(os.environ,PYTHONPATH=str(ROOT)),
                         capture_output=True,text=True,timeout=100)
        raw=p.stdout+'\n'+p.stderr
        summary=re.search(r'^(?:(\d+) passed)?(?:,\s*(\d+) skipped)?(?:,\s*(\d+) failed)?(?:,\s*\d+ warnings?)? in [\d.]+s$',raw,re.MULTILINE)
        passed=int(summary.group(1) or 0) if summary else 0
        skipped=int(summary.group(2) or 0) if summary else 0
        failed=int(summary.group(3) or 0) if summary else 0
        if not summary or p.returncode!=0:
            failed=max(failed,1)
        row={'test_file':item.name,'return_code':p.returncode,'passed':passed,
             'skipped':skipped,'failed':failed,'elapsed_seconds':round(time.monotonic()-start,2),
             'final_line':raw.strip().splitlines()[-1] if raw.strip() else ''}
    except subprocess.TimeoutExpired as exc:
        raw=(exc.stdout or b'').decode(errors='replace') if isinstance(exc.stdout,bytes) else (exc.stdout or '')
        row={'test_file':item.name,'return_code':124,'passed':0,'skipped':0,'failed':1,
             'elapsed_seconds':round(time.monotonic()-start,2),'final_line':'TIMEOUT_NOT_VERIFIED'}
    (OUT/(item.stem+'.log')).write_text(raw)
    results.append(row)
    print(item.name,row['passed'],'PASS',row['skipped'],'SKIP',row['failed'],'FAIL',flush=True)
report={'status':'PASS' if all(r['return_code']==0 and r['failed']==0 for r in results) else 'FAIL',
        'method':'INDIVIDUAL_COMPLETE_PYTEST_PROCESSES_NOT_MONOLITHIC_CI',
        'passed':sum(r['passed'] for r in results),'skipped':sum(r['skipped'] for r in results),
        'failed':sum(r['failed'] for r in results),'files':results}
(OUT/'SHARD_REPORT.json').write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
print('FINAL',json.dumps({k:report[k] for k in ('status','passed','skipped','failed')}),flush=True)
sys.exit(0 if report['status']=='PASS' else 1)
