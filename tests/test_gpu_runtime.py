from types import SimpleNamespace

import torch

from scan2cad_recovery.gpu_pointcloud import get_torch_device
from scan2cad_recovery.gpu_runtime import cuda_is_usable
import pytest
pytestmark = pytest.mark.gpu


def _probe(*, available, device_count):
    return SimpleNamespace(
        cuda=SimpleNamespace(
            is_available=lambda: available,
            device_count=lambda: device_count,
            synchronize=lambda: None,
        ),
        empty=lambda *_args, **_kwargs: SimpleNamespace(fill_=lambda _value: None),
    )


def test_cuda_probe_requires_a_visible_device_even_when_driver_reports_available():
    assert cuda_is_usable(_probe(available=True, device_count=0)) is False


def test_cuda_probe_accepts_an_available_visible_device():
    assert cuda_is_usable(_probe(available=True, device_count=1)) is True


def test_cuda_probe_executes_and_synchronizes_a_real_device_operation():
    calls = []

    class Tensor:
        def fill_(self, value):
            calls.append(("fill", value))

    probe = _probe(available=True, device_count=1)
    probe.empty = lambda size, *, device: calls.append(("empty", size, device)) or Tensor()
    probe.cuda.synchronize = lambda: calls.append(("synchronize",))

    assert cuda_is_usable(probe) is True
    assert calls == [("empty", 1, "cuda"), ("fill", 1), ("synchronize",)]


def test_cuda_probe_fails_closed_when_driver_probe_raises():
    def failed_probe():
        raise RuntimeError("CUDA driver unavailable")

    probe = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True, device_count=failed_probe))
    assert cuda_is_usable(probe) is False


def test_cuda_probe_fails_closed_when_real_operation_fails():
    probe = _probe(available=True, device_count=1)
    probe.empty = lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("CUDA op failed"))

    assert cuda_is_usable(probe) is False


def test_point_cloud_device_falls_back_to_cpu_when_no_cuda_device_is_visible(monkeypatch):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "device_count", lambda: 0)

    assert get_torch_device().type == "cpu"


def test_cuda_probe_respects_nested_cpu_scope(monkeypatch):
    from scan2cad_recovery.gpu_scheduler import GPUScheduler
    monkeypatch.delenv("SCAN2CAD_FORCE_CPU", raising=False)
    probe = _probe(available=True, device_count=1)
    assert cuda_is_usable(probe)
    with GPUScheduler.cpu_scope():
        assert not cuda_is_usable(probe)
        assert not GPUScheduler.is_gpu_available()
    assert cuda_is_usable(probe)
