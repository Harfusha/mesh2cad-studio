"""Conservative bounded scan input loader; never infers scale from STL/OBJ."""
from __future__ import annotations
from pathlib import Path
import hashlib
import struct
import numpy as np

class ScanError(ValueError):
    pass

MAX_BYTES=128 * 1024 * 1024
MAX_POINTS=500_000
MAX_TRIANGLES=2_000_000


def file_sha256(path: Path) -> bytes:
    digest = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.digest()


def stage_scan_file(source: Path, destination: Path) -> int:
    if not source.is_file() or source.is_symlink():
        raise ScanError('INVALID_SCAN_FILE_OR_SIZE')
    if source.stat().st_size > MAX_BYTES:
        raise ScanError('FILE_SIZE_LIMIT')
    size = 0
    with source.open('rb') as src, destination.open('xb') as dst:
        while True:
            chunk = src.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                raise ScanError('FILE_SIZE_LIMIT')
            dst.write(chunk)
    if size == 0:
        raise ScanError('EMPTY_SCAN')
    return size


def _sample_binary_stl(path: Path, *, with_face_indices: bool = False):
    size = path.stat().st_size
    if size < 84:
        return None
    with path.open('rb') as fh:
        header = fh.read(84)
    triangle_count = struct.unpack('<I', header[80:84])[0]
    if size != 84 + triangle_count * 50:
        return None
    if triangle_count == 0:
        raise ScanError('DEGENERATE_MESH')
    if triangle_count > MAX_TRIANGLES:
        raise ScanError('TRIANGLE_COUNT_LIMIT')

    dtype = np.dtype([
        ('normal', '<f4', (3,)),
        ('vertices', '<f4', (3, 3)),
        ('attribute', '<u2'),
    ])
    mesh = np.memmap(path, dtype=dtype, mode='r', offset=84, shape=(triangle_count,))
    areas = np.empty(triangle_count, dtype=np.float64)
    chunk_size = 100_000
    for start in range(0, triangle_count, chunk_size):
        stop = min(start + chunk_size, triangle_count)
        vertices = np.asarray(mesh[start:stop]['vertices'], dtype=np.float64)
        if not np.isfinite(vertices).all():
            raise ScanError('INVALID_TRIANGLES')
        cross = np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0])
        areas[start:stop] = np.linalg.norm(cross, axis=1) * 0.5

    total_area = float(areas.sum(dtype=np.float64))
    if not np.isfinite(total_area) or total_area <= 0:
        raise ScanError('DEGENERATE_MESH')
    cumulative = np.cumsum(areas)
    seed = int.from_bytes(file_sha256(path)[:8], 'big')
    rng = np.random.default_rng(seed)
    sample_count = min(MAX_POINTS, max(35_000, min(60_000, triangle_count * 8)))
    chosen = np.searchsorted(cumulative, rng.random(sample_count) * total_area, side='right')
    chosen = np.minimum(chosen, triangle_count - 1)
    triangles = np.asarray(mesh[chosen]['vertices'], dtype=np.float64)
    del mesh

    uv = rng.random((sample_count, 2))
    flipped = uv.sum(axis=1) > 1
    uv[flipped] = 1 - uv[flipped]
    points = (triangles[:, 0]
            + uv[:, 0, None] * (triangles[:, 1] - triangles[:, 0])
            + uv[:, 1, None] * (triangles[:, 2] - triangles[:, 0]))
    return (points, chosen) if with_face_indices else points


TYPE_MAP = {
    'float': '<f4', 'float32': '<f4',
    'double': '<f8', 'float64': '<f8',
    'char': '<i1', 'int8': '<i1',
    'uchar': '<u1', 'uint8': '<u1',
    'short': '<i2', 'int16': '<i2',
    'ushort': '<u2', 'uint16': '<u2',
    'int': '<i4', 'int32': '<i4',
    'uint': '<u4', 'uint32': '<u4',
}


def read_ply(path: Path) -> np.ndarray:
    # ASCII or binary little-endian PLY point-cloud with vertex properties.
    with path.open('rb') as fh:
        magic=fh.readline()
        if magic not in (b'ply\n', b'ply\r\n'):raise ScanError('NOT_PLY')
        fmt=fh.readline().strip()
        if fmt not in (b'format ascii 1.0', b'format binary_little_endian 1.0'):
            raise ScanError('UNSUPPORTED_PLY_FORMAT')
        is_binary = (fmt == b'format binary_little_endian 1.0')
        count=None;props=[];element=None;has_faces=False
        for i in range(100):
            line=fh.readline()
            if not line or len(line)>1024:raise ScanError('INVALID_PLY_HEADER')
            v=line.decode('ascii',errors='strict').strip().split()
            if not v:continue
            if v[0]=='end_header':break
            if v[0]=='element':
                if len(v)!=3:raise ScanError('INVALID_PLY_ELEMENT')
                element=v[1]
                if element=='vertex':
                    count=int(v[2])
                    if not (3<=count<=MAX_POINTS):raise ScanError('POINT_COUNT_LIMIT')
                elif element=='face':
                    has_faces=True
            if v[0]=='property' and element=='vertex':
                if len(v)!=3 or v[1] not in TYPE_MAP:
                    raise ScanError('INVALID_PLY_VERTEX_PROPERTY')
                props.append((v[1], v[2]))
        else:raise ScanError('PLY_HEADER_TOO_LONG')
        prop_names = [p[1] for p in props]
        if count is None or not set(('x','y','z'))<=set(prop_names):
            raise ScanError('MISSING_XYZ')
        if is_binary:
            dt = np.dtype([(name, TYPE_MAP[t]) for t, name in props])
            total_bytes = dt.itemsize * count
            raw = fh.read(total_bytes)
            if len(raw) != total_bytes: raise ScanError('INVALID_VERTEX')
            arr = np.frombuffer(raw, dtype=dt, count=count)
            points = np.column_stack([arr['x'], arr['y'], arr['z']]).astype(np.float64)
        else:
            ixyz=[prop_names.index(k) for k in ('x','y','z')]
            points=np.empty((count,3),dtype=np.float64)
            for i in range(count):
                line=fh.readline()
                if len(line)>2048:raise ScanError('INVALID_VERTEX_LINE')
                try:
                    values=line.split()
                    if len(values)!=len(props):raise ValueError()
                    points[i]=[float(values[j]) for j in ixyz]
                except (ValueError,IndexError) as exc: raise ScanError('INVALID_VERTEX') from exc
        if not has_faces and fh.read().strip():raise ScanError('UNEXPECTED_TRAILING_DATA')
    return points


def _load_scan(path:Path, kind:str, *, with_face_indices:bool=False):
    if not path.is_file() or path.is_symlink() or path.stat().st_size>MAX_BYTES:
        raise ScanError('INVALID_SCAN_FILE_OR_SIZE')
    chosen = None
    if kind=='ply':p=read_ply(path)
    elif kind in ('obj','stl'):
        sampled = _sample_binary_stl(path, with_face_indices=with_face_indices) if kind == 'stl' else None
        if sampled is not None and with_face_indices:
            p, chosen = sampled
        else:
            p = sampled
        if p is not None:
            if p.ndim!=2 or p.shape[1]!=3 or not (3<=len(p)<=MAX_POINTS) or not np.isfinite(p).all():
                raise ScanError('INVALID_POINT_CLOUD')
            if float(np.max(np.abs(p)))>1e7:raise ScanError('COORDINATE_RANGE_LIMIT')
            return (p, chosen) if with_face_indices else p
        import trimesh
        try:
            mesh=trimesh.load(path,file_type=kind,force='mesh',process=False)
            if not isinstance(mesh,trimesh.Trimesh) or len(mesh.faces)>MAX_TRIANGLES:
                raise ScanError('INVALID_OR_OVERSIZED_MESH')
            faces=np.asarray(mesh.triangles,dtype=np.float64)
            areas=np.asarray(mesh.area_faces,dtype=np.float64)
            if faces.ndim!=3 or faces.shape[1:]!=(3,3) or not np.isfinite(faces).all() or not np.isfinite(areas).all():
                raise ScanError('INVALID_TRIANGLES')
            if np.sum(areas)<=0:raise ScanError('DEGENERATE_MESH')
            # [D] Deterministic area-weighted surface samples; never treat
            # nonuniform vertex counts as geometric measurement weights.
            seed=int.from_bytes(file_sha256(path)[:8],'big')
            rng=np.random.default_rng(seed)
            sample_count=min(MAX_POINTS,max(35_000,min(60_000,len(faces)*8)))
            chosen=rng.choice(len(faces),size=sample_count,p=areas/np.sum(areas))
            triangles=faces[chosen]
            uv=rng.random((sample_count,2))
            flipped=uv.sum(axis=1)>1
            uv[flipped]=1-uv[flipped]
            p=triangles[:,0]+uv[:,0,None]*(triangles[:,1]-triangles[:,0])+uv[:,1,None]*(triangles[:,2]-triangles[:,0])
        except ScanError:raise
        except Exception as exc:raise ScanError('INVALID_MESH') from exc
    else:raise ScanError('UNSUPPORTED_SCAN_TYPE')
    if p.ndim!=2 or p.shape[1]!=3 or not (3<=len(p)<=MAX_POINTS) or not np.isfinite(p).all():
        raise ScanError('INVALID_POINT_CLOUD')
    if float(np.max(np.abs(p)))>1e7:raise ScanError('COORDINATE_RANGE_LIMIT')
    return (p, chosen) if with_face_indices else p


def load_scan(path:Path, kind:str)->np.ndarray:
    return _load_scan(path, kind)


def load_scan_with_face_indices(path:Path, kind:str):
    """Return legacy samples and their source face indices, or None for PLY.

    Indices refer to the unprocessed triangles read from this exact source;
    no samples, and therefore no evidence of membership, exist for many faces.
    They are not themselves a safe face-removal mask.
    """
    return _load_scan(path, kind, with_face_indices=True)


def sampling_provenance(path:Path,kind:str,sample_count:int)->dict:
    if kind=='ply':
        return {'method':'PLY_INPUT_POINTS','count':sample_count}
    digest=file_sha256(path)
    return {'method':'AREA_WEIGHTED_BARYCENTRIC','count':sample_count,
            'random_seed':int.from_bytes(digest[:8],'big'),
            'source_mesh_sha256':digest.hex()}


def write_binary_ply(path: Path, points: np.ndarray, comments: list[str] | None = None) -> None:
    """Export point cloud (N, 3) to compact binary little-endian PLY format (§13)."""
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ScanError("INVALID_POINT_CLOUD_FOR_EXPORT")
    n = len(points)
    header = [
        "ply",
        "format binary_little_endian 1.0",
        "comment generated by Scan2CAD Studio binary exporter",
    ]
    if comments:
        for c in comments:
            header.append(f"comment {c}")
    header.extend([
        f"element vertex {n}",
        "property float x",
        "property float y",
        "property float z",
        "end_header",
    ])
    header_bytes = ("\n".join(header) + "\n").encode("ascii")
    data_bytes = points.astype("<f4").tobytes()
    path.write_bytes(header_bytes + data_bytes)

