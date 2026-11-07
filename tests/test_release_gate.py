from scan2cad_recovery.release_gate import evaluate


def test_release_gate_never_claims_windows_or_ai_acceptance():
    from pathlib import Path
    report=evaluate(Path.cwd())
    assert report['status']=='NOT_RELEASED'
    assert report['real_scan_acceptance_count']==0
    assert report['required_real_scans']==15
    assert report['gates']['GATE_6_RELEASE_V1']['status']=='BLOCKED'
    assert report['gates']['GATE_5_AI_OPENCODE']['status']=='BLOCKED'
