"""Conservative bounded scan input loader; never infers scale from STL/OBJ."""
from __future__ import annotations
from pathlib import Path
import hashlib
import numpy as np

class ScanError(ValueError):
    pass

MAX_BYTES=25_000_000
MAX_POINTS=500_000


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


def load_scan(path:Path, kind:str)->np.ndarray:
    if not path.is_file() or path.is_symlink() or path.stat().st_size>MAX_BYTES:
        raise ScanError('INVALID_SCAN_FILE_OR_SIZE')
    if kind=='ply':p=read_ply(path)
    elif kind in ('obj','stl'):
        import trimesh
        try:
            mesh=trimesh.load(path,file_type=kind,force='mesh',process=False)
            if not isinstance(mesh,trimesh.Trimesh) or len(mesh.vertices)>MAX_POINTS or len(mesh.faces)>MAX_POINTS:
                raise ScanError('INVALID_OR_OVERSIZED_MESH')
            faces=np.asarray(mesh.triangles,dtype=np.float64)
            areas=np.asarray(mesh.area_faces,dtype=np.float64)
            if faces.ndim!=3 or faces.shape[1:]!=(3,3) or not np.isfinite(faces).all() or not np.isfinite(areas).all():
                raise ScanError('INVALID_TRIANGLES')
            if np.sum(areas)<=0:raise ScanError('DEGENERATE_MESH')
            # [D] Deterministic area-weighted surface samples; never treat
            # nonuniform vertex counts as geometric measurement weights.
            seed=int.from_bytes(hashlib.sha256(path.read_bytes()).digest()[:8],'big')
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
    return p


def sampling_provenance(path:Path,kind:str,sample_count:int)->dict:
    if kind=='ply':
        return {'method':'PLY_INPUT_POINTS','count':sample_count}
    digest=hashlib.sha256(path.read_bytes()).digest()
    return {'method':'AREA_WEIGHTED_BARYCENTRIC','count':sample_count,
            'random_seed':int.from_bytes(digest[:8],'big'),
            'source_mesh_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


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

