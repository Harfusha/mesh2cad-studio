import numpy as np
import pytest

from scan2cad_recovery.scan_cleaning import _basis, _sector_cost, propose_rotational_mesh, propose_rotational_symmetry
pytestmark = pytest.mark.unit


def mesh(missing=3):
    vertices, faces = [], []
    for height in (0., 4.):
        base = np.array([[2.,.3,height], [2.1,.4,height], [2.,.4,height+.1]])
        for sector in range(4):
            if height and sector == missing:
                continue
            a = sector*np.pi/2
            rotation = np.array([[np.cos(a),-np.sin(a),0], [np.sin(a),np.cos(a),0], [0,0,1]])
            vertices.extend(base @ rotation.T)
            faces.append([len(vertices)-3,len(vertices)-2,len(vertices)-1])
    return np.asarray(vertices), np.asarray(faces)


def review(vertices, faces, **kwargs):
    return propose_rotational_mesh(vertices, faces, axis_origin=[0,0,0], axis_direction=[0,0,1],
                                   tolerance=.01, **kwargs)


def test_rotational_subdivision_extreme_midpoints_preserve_numerical_errors():
    vertices = np.array([[1e16, 1e16, 0], [1e16 + 2, 1e16, 0], [1e16, 1e16 + 2, 0]])
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    with np.errstate(all="warn"), pytest.warns(RuntimeWarning) as recorded:
        result = review(vertices, faces)
    assert result["status"] == "PREVIEW_ONLY"
    assert len(recorded) == 4
    assert all("invalid value encountered in divide" in str(item.message) for item in recorded)
    with np.errstate(all="raise"), pytest.raises(FloatingPointError, match="invalid value encountered in divide"):
        review(vertices, faces)


def test_sector_similarity_exposes_different_radial_profiles():
    points=[]
    for sector in range(4):
        angle=(sector+.5)*np.pi/2
        radius=4. if sector==3 else 1.
        for height in np.linspace(0, 3, 20):
            points.append([radius*np.cos(angle),radius*np.sin(angle),height])
    cost,_,counts,similarity=_sector_cost(np.asarray(points),np.zeros(3),np.array([0.,0.,1.]))
    assert counts == [20,20,20,20]
    assert min(similarity) < .05
    assert all(.6 < value < .7 for value in sorted(similarity)[1:])
    assert 1.0 - np.mean(similarity) > .45


def test_sector_cost_matches_histogram2d_reference_for_rotated_axis():
    rng = np.random.default_rng(319)
    points = rng.normal(0.0, 1.0, size=(800, 3))
    origin = np.array([0.12, -0.08, 0.01])
    axis = np.array([0.07, -0.11, 0.991])
    axis /= np.linalg.norm(axis)
    first, second = _basis(axis)
    relative = points - origin
    height = relative @ axis
    radius = np.hypot(relative @ first, relative @ second)
    angle = (np.arctan2(relative @ second, relative @ first) + 2 * np.pi) % (2 * np.pi)
    z_bins = np.linspace(height.min() - 1e-9, height.max() + 1e-9, 5)
    r_bins = np.linspace(0, max(radius.max(), 1e-9) + 1e-9, 7)
    matrix, counts, occupied = [], [], 0
    for sector in range(4):
        mask = (angle >= sector * np.pi / 2) & (angle < (sector + 1) * np.pi / 2)
        hist, _, _ = np.histogram2d(height[mask], radius[mask], bins=(z_bins, r_bins))
        counts.append(int(mask.sum()))
        hist /= max(float(hist.sum()), 1.0)
        occupied += int(np.count_nonzero(hist))
        matrix.append(hist.ravel())
    matrix = np.asarray(matrix)
    similarities = []
    for index in range(4):
        peers = np.delete(matrix, index, axis=0).mean(axis=0)
        similarities.append(float(np.clip(1.0 - 0.5 * np.abs(matrix[index] - peers).sum(), 0.0, 1.0)))
    expected = (float(np.clip(np.mean(np.std(matrix, axis=0)) * 4.0, 0.0, 1.0)), occupied, counts, similarities)

    actual = _sector_cost(points, origin, axis)

    assert actual[0] == pytest.approx(expected[0], abs=1e-15)
    assert actual[1:3] == expected[1:3]
    assert actual[3] == pytest.approx(expected[3], abs=1e-15)


def test_different_sector_profiles_require_clarification():
    points=[]
    for sector in range(4):
        for angle in np.linspace(sector*np.pi/2+.1,(sector+1)*np.pi/2-.1,12):
            for height in np.linspace(0, 3, 10):
                radius=4. if sector==3 else 1.
                points.append([radius*np.cos(angle),radius*np.sin(angle),height])
    result=propose_rotational_symmetry(np.asarray(points),gizmo='line',axis_origin=[0,0,0],
                                       axis_direction=[0,0,1],auto_adjust=False)
    assert result['status']=='NEEDS_CLARIFICATION'
    assert result['reason']=='ROTATIONAL_INTENT_UNCLEAR'
    assert result['four_sector_similarity'] < .8
    assert not result['candidate_created']


@pytest.mark.parametrize('missing', range(4))
def test_rotational_patch_requires_three_consistent_source_faces(missing):
    v,f = mesh(missing); original = v.copy()
    result = review(v,f)
    assert result['added_triangles'].shape == (1,3,3)
    assert result['source_face_indices'].shape == (1,3)
    angle = np.arctan2(result['added_triangles'][0,:,1].mean(),result['added_triangles'][0,:,0].mean()) % (2*np.pi)
    assert int(angle/(np.pi/2)) == missing
    assert np.array_equal(v, original)
    assert result['candidate_created'] is False


def test_rotational_patch_respects_protected_target_and_source():
    v,f=mesh()
    target=review(v,f)['added_triangles'][0].mean(axis=0)
    assert len(review(v,f,excluded_regions=[{'center':target.tolist(),'radius':.05}])['added_triangles']) == 0
    source=v[f[4]].mean(axis=0)
    assert len(review(v,f,excluded_regions=[{'center':source.tolist(),'radius':.05}])['added_triangles']) == 0


def test_rotational_patch_rejects_ambiguous_or_wrong_oriented_sources():
    v,f=mesh(); duplicate=np.vstack([f,f[-1]])
    assert len(review(v,duplicate)['added_triangles']) == 0
    bad=f.copy();bad[-1]=bad[-1][[0,2,1]]
    assert len(review(v,bad)['added_triangles']) == 0


def test_rotational_patch_never_overwrites_existing_faces():
    v,f=mesh(missing=None)
    assert len(review(v,f)['added_triangles']) == 0


def test_rotational_patch_handles_transformed_axis():
    v,f=mesh(); a=.54
    rotation=np.array([[1,0,0],[0,np.cos(a),-np.sin(a)],[0,np.sin(a),np.cos(a)]])
    shift=np.array([5.,-3.,2.])
    transformed=v @ rotation.T + shift
    result=propose_rotational_mesh(transformed,f,axis_origin=shift,axis_direction=rotation[:,2],tolerance=.01)
    assert result['added_triangles'].shape == (1,3,3)
    assert np.allclose(result['added_triangles'][0],review(v,f)['added_triangles'][0] @ rotation.T + shift)


def test_rotational_patch_rejects_nonreciprocal_correspondence():
    v,f=mesh(); duplicate=v[f[4]]+np.array([0,0,.006])
    v=np.vstack([v,duplicate]); f=np.vstack([f,[len(v)-3,len(v)-2,len(v)-1]])
    assert len(review(v,f)['added_triangles']) == 0


def subdivided_mesh():
    v,f=mesh(missing=3)
    triangles=list(v[f])
    for index in (6,5):
        a,b,c=triangles.pop(index);ab=(a+b)/2;bc=(b+c)/2;ca=(c+a)/2
        triangles.extend([np.array([a,ab,ca]),np.array([ab,b,bc]),
                          np.array([ca,bc,c]),np.array([ab,bc,ca])])
    vertices=np.asarray(triangles).reshape(-1,3)
    faces=np.arange(len(vertices)).reshape(-1,3)
    return vertices,faces,triangles


def test_rotational_patch_accepts_exact_subdivision_in_supporting_sectors():
    vertices,faces,triangles=subdivided_mesh()
    result=review(vertices,faces)
    assert result['added_triangles'].shape==(1,3,3)
    assert result['requires_full_resolution'] is True
    protected={'center':triangles[-1].mean(axis=0).tolist(),'radius':.01}
    assert len(review(vertices,faces,excluded_regions=[protected])['added_triangles'])==0


def test_subdivision_with_missing_reversed_or_duplicated_face_is_ambiguous():
    v,f,_=subdivided_mesh()
    assert len(review(v,f[:-1])['added_triangles'])==0
    reversed_faces=f.copy();reversed_faces[-1]=reversed_faces[-1][[0,2,1]]
    assert len(review(v,reversed_faces)['added_triangles'])==0
    duplicate=np.vstack([f,f[-1]])
    assert len(review(v,duplicate)['added_triangles'])==0


def edge_split_mesh(edge=0):
    v,f=mesh(missing=3)
    triangles=list(v[f])
    for index in (6,5):
        tri=triangles.pop(index)
        a,b,c=tri[edge],tri[(edge+1)%3],tri[(edge+2)%3]
        midpoint=(a+b)/2
        triangles.extend([np.array([a,midpoint,c]),np.array([midpoint,b,c])])
    vertices=np.asarray(triangles).reshape(-1,3)
    faces=np.arange(len(vertices)).reshape(-1,3)
    return vertices,faces,triangles


@pytest.mark.parametrize('edge', range(3))
def test_rotational_patch_accepts_two_triangle_edge_splits(edge):
    vertices,faces,triangles=edge_split_mesh(edge)
    result=review(vertices,faces)
    assert result['added_triangles'].shape==(1,3,3)
    assert result['requires_full_resolution'] is True
    assert len(review(vertices,faces[:-1])['added_triangles'])==0
    reversed_faces=faces.copy(); reversed_faces[-1]=reversed_faces[-1][[0,2,1]]
    assert len(review(vertices,reversed_faces)['added_triangles'])==0
    assert len(review(vertices,np.vstack([faces,faces[-1]]))['added_triangles'])==0
    protected={'center':triangles[-1].mean(axis=0).tolist(),'radius':.01}
    assert len(review(vertices,faces,excluded_regions=[protected])['added_triangles'])==0
