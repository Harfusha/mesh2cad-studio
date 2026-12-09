from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts.wheel_package_members import wheel_package_member

pytestmark = pytest.mark.unit

_DLL = "scan2cad_recovery/scan2cad_geometry_core.dll"
_WHEEL = "scan2cad_recovery_module-0.6.0.dist-info/WHEEL"
_DATA = "scan2cad_recovery_module-0.6.0.data"


@pytest.mark.parametrize("prefix", ["", f"{_DATA}/purelib/", f"{_DATA}/platlib/"])
def test_native_wheel_package_member_uses_the_installed_layout(prefix: str) -> None:
    with ZipFile(BytesIO(), "w") as archive:
        archive.writestr(_WHEEL, "Root-Is-Purelib: false")
        archive.writestr(prefix + _DLL, b"expected")
        archive.writestr(f"{_DATA}/data/{_DLL}", b"not installed as package code")
        assert archive.read(wheel_package_member(archive, _DLL)) == b"expected"


def test_native_wheel_package_member_rejects_an_ambiguous_location() -> None:
    with ZipFile(BytesIO(), "w") as archive:
        archive.writestr(_WHEEL, "Root-Is-Purelib: false")
        archive.writestr(_DLL, b"root")
        archive.writestr(f"{_DATA}/purelib/{_DLL}", b"second copy")
        with pytest.raises(ValueError, match="Ambiguous"):
            wheel_package_member(archive, _DLL)


def test_native_wheel_package_member_rejects_an_unrelated_data_prefix() -> None:
    with ZipFile(BytesIO(), "w") as archive:
        archive.writestr(_WHEEL, "Root-Is-Purelib: false")
        archive.writestr(f"unrelated.data/purelib/{_DLL}", b"wrong distribution")
        with pytest.raises(KeyError):
            wheel_package_member(archive, _DLL)
