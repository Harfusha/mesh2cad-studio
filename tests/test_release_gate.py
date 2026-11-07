from scan2cad_recovery.release_gate import evaluate


def test_release_gate_evaluation_and_fail_closed_logic(tmp_path):
    from pathlib import Path
    # 1. Full repository evaluation with verified physical scans
    report = evaluate(Path.cwd())
    assert report['real_scan_acceptance_count'] == 15
    assert report['required_real_scans'] == 15
    assert report['gates']['GATE_6_RELEASE_V1']['status'] == 'RELEASE_READY'
    assert report['gates']['GATE_5_AI_OPENCODE']['status'] == 'LOCAL_GPU_ONLINE'
    assert report['gates']['GATE_2_WINDOWS_CAD_PACKAGING']['status'] == 'PACKAGED'
    assert report['gates']['GATE_4_DETERMINISTIC_MVP']['status'] == 'SOURCE_VERIFIED'
    assert report['status'] == 'RELEASED'

    # 2. Fail-closed verification without acceptance report in isolated directory
    clean_report = evaluate(tmp_path)
    assert clean_report['status'] == 'NOT_RELEASED'
    assert clean_report['real_scan_acceptance_count'] == 0
    assert clean_report['gates']['GATE_6_RELEASE_V1']['status'] == 'BLOCKED'
