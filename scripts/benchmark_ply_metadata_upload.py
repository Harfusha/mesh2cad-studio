"""Compare colored PLY upload with original and batched metadata counting."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

os.environ["CUDA_VISIBLE_DEVICES"] = "-1"

from fastapi.testclient import TestClient

from scan2cad_recovery import importers
from scan2cad_recovery.api import create_app


def main() -> None:
    code = inspect.getsource(importers._ply_intake_counts)
    marker = 'if len(list_properties) == 1:'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(compile(code.replace(marker, 'if False:', 1), importers.__file__, 'exec'), namespace)
    baseline = namespace['_ply_intake_counts']
    candidate = importers._ply_intake_counts
    payload = Path('fixtures/real_scans/cycloidal.ply').read_bytes()
    samples: dict[str, list[float]] = {'baseline': [], 'candidate': []}
    expected: tuple[str, int | None, Any] | None = None
    with tempfile.TemporaryDirectory(prefix='scan2cad-ply-metadata-http-') as temp:
        app = create_app(Path(temp), token='T' * 48)
        with TestClient(app, base_url='http://127.0.0.1', headers={
            'Authorization': 'Bearer ' + 'T' * 48, 'Origin': 'http://127.0.0.1'
        }) as client:
            for iteration in range(7):
                order = ('baseline', 'candidate') if iteration % 2 == 0 else ('candidate', 'baseline')
                for mode in order:
                    project = client.post('/api/v1/projects', json={'name': f'{mode}-{iteration}'})
                    project.raise_for_status()
                    calls: list[tuple[int | None, int | None]] = []
                    function = baseline if mode == 'baseline' else candidate
                    def count(path: Path) -> tuple[int | None, int | None]:
                        value = function(path)
                        calls.append(value)
                        return value
                    importers._ply_intake_counts = count
                    started = time.perf_counter()
                    response = client.post(f"/api/v1/projects/{project.json()['id']}/upload?expected_revision=0&filename=scan.ply",
                                           content=payload, headers={'Content-Type': 'application/octet-stream'})
                    samples[mode].append((time.perf_counter() - started) * 1000)
                    response.raise_for_status()
                    value = response.json()
                    result = (value['sha256'], value['point_count'], value['intake_metadata'])
                    assert calls == [(21384, 43368)]
                    if expected is not None:
                        assert result == expected
                    expected = result
    print(json.dumps({'input_sha256': hashlib.sha256(payload).hexdigest(), 'parity': True,
                      'samples_ms': samples, 'median_ms': {k: statistics.median(v) for k, v in samples.items()}}, indent=2))


if __name__ == '__main__':
    main()
