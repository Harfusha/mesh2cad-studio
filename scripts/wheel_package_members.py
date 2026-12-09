"""Find members installed into the Python package by a wheel."""

from zipfile import ZipFile, ZipInfo


def wheel_package_member(archive: ZipFile, path: str) -> ZipInfo:
    """Resolve a package path at the root or in the wheel's library spread."""
    entries = archive.infolist()
    suffix = ".dist-info/WHEEL"
    prefixes = {
        entry.filename.removesuffix(suffix) + ".data"
        for entry in entries
        if entry.filename.endswith(suffix) and entry.filename.count("/") == 1
    }
    if len(prefixes) > 1:
        raise ValueError("Ambiguous wheel metadata directories")
    names = {path}
    for prefix in prefixes:
        names.add(f"{prefix}/purelib/{path}")
        names.add(f"{prefix}/platlib/{path}")
    matches = [entry for entry in entries if entry.filename in names]
    if not matches:
        raise KeyError(path)
    if len(matches) != 1:
        raise ValueError(f"Ambiguous wheel package path: {path}")
    return matches[0]
