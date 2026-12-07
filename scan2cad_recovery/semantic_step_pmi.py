"""Geometry-bound AP242 GD&T export using the native XCAF STEP writer."""

from __future__ import annotations

import hashlib
import math
import os
import re
import tempfile
import threading
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, cast

import cadquery as cq
from OCP import Interface, STEPCAFControl, StepBasic, StepDimTol, StepShape, TCollection, TDataStd, TDF, TDocStd  # type: ignore[import-untyped]
from OCP import XCAFDimTolObjects as X
from OCP import XCAFDoc as D
from OCP.IFSelect import IFSelect_RetDone  # type: ignore[import-untyped]

AP242_SCHEMA = "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF"
_EXPORT_LOCK = threading.RLock()


def _read_solid(path: Path) -> cq.Shape:
    try:
        _validate_step_envelope(path.read_bytes())
        shapes = cq.importers.importStep(str(path)).vals()
        if len(shapes) == 1:
            shape = shapes[0]
            if isinstance(shape, cq.Shape):
                solids = shape.Solids()
                if (len(solids) == 1 and shape.isValid() and shape.Volume() > 0
                        and _contains_only_solid_geometry(shape, solids[0])):
                    return shape
    except Exception as exc:
        raise ValueError("INVALID_STEP_FILE: Cannot import a valid solid") from exc
    raise ValueError("INVALID_STEP_FILE: Expected exactly one valid solid")


def _contains_only_solid_geometry(shape: Any, solid: Any) -> bool:
    return all(set(getattr(solid, kind)()).issuperset(getattr(shape, kind)())
               for kind in ("Faces", "Edges", "Vertices"))


def _validate_step_envelope(raw: bytes) -> None:
    """Check section markers only; OCP remains responsible for STEP syntax."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
    text = text.lstrip("\ufeff \t\r\n")
    upper = text.upper()
    header_start = upper.find("HEADER;")
    header_end = upper.find("ENDSEC;", header_start) if header_start >= 0 else -1
    data_match = (re.search(r"\bDATA\s*(?:\([^;]*\))?\s*;", text[header_end + 7:], re.I)
                  if header_end >= 0 else None)
    data_end = upper.find("ENDSEC;", header_end + 7 + data_match.end()) if data_match else -1
    if not (upper.startswith("ISO-10303-21;") and header_end >= 0 and data_match
            and data_end >= 0 and upper.find("END-ISO-10303-21;", data_end) >= 0):
        raise ValueError("missing ISO 10303-21 envelope")


def _face_signature(face: Any) -> tuple[str, tuple[float, ...]]:
    box = face.BoundingBox()
    return face.geomType(), (float(face.Area()), *face.Center().toTuple(),
                             box.xmin, box.ymin, box.zmin, box.xmax, box.ymax, box.zmax)


def _same_face(left: tuple[str, tuple[float, ...]], right: tuple[str, tuple[float, ...]]) -> bool:
    return left[0] == right[0] and all(math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-6)
                                      for a, b in zip(left[1], right[1], strict=True))


def _new_document() -> Any:
    return TDocStd.TDocStd_Document(TCollection.TCollection_ExtendedString("XmlXCAF"))


def inspect_step_pmi_features(base_step_path: Path | str) -> dict[str, Any]:
    """List face selectors bound to the exact input STEP bytes (zero-based)."""
    data = Path(base_step_path).read_bytes()
    with _EXPORT_LOCK, tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "source.step"
        source.write_bytes(data)
        shape = _read_solid(source)
        faces = []
        for index, face in enumerate(shape.Faces()):
            info = {"face_index": index, "surface_type": face.geomType(),
                    "area_mm2": float(face.Area()), "center_mm": list(face.Center().toTuple())}
            if face.geomType() == "CYLINDER":
                info["diameter_mm"] = 2.0 * float(face._geomAdaptor().Cylinder().Radius())
            faces.append(info)
        return {"source_sha256": hashlib.sha256(data).hexdigest(), "faces": faces}


def _numeric(annotation: dict[str, Any], key: str) -> float:
    value = annotation.get(key)
    if type(value) not in (int, float):
        raise ValueError(f"INVALID_PMI_VALUE: {key}")
    number = cast(int | float, value)
    if not math.isfinite(number):
        raise ValueError(f"INVALID_PMI_VALUE: {key}")
    return float(number)


def _ascii_name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or not value.isascii() or not value.isprintable():
        raise ValueError("INVALID_PMI_NAME")
    return value.strip()


def export_step_with_pmi(
    base_step_path: Path | str, output_step_path: Path | str,
    pmi_annotations: list[dict[str, Any]], part_number: str = "S2C-PART-001",
    *, expected_source_sha256: str | None = None,
) -> dict[str, Any]:
    """Export explicit face-bound numerical size and form tolerances; never infer PMI.

    Thread, roughness and tolerance-class annotations are rejected rather than
    represented as fake semantic STEP entities. A bound source hash is mandatory.
    The OCP writer emits standard PMI names; custom ``feature`` labels are not preserved.
    """
    source_path, output_path = Path(base_step_path), Path(output_step_path)
    data = source_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_source_sha256:
        raise ValueError("PMI_SOURCE_HASH_REQUIRED_OR_MISMATCH")
    if source_path.resolve() == output_path.resolve():
        raise ValueError("PMI_OUTPUT_MUST_NOT_OVERWRITE_SOURCE")
    if not pmi_annotations:
        raise ValueError("PMI_ANNOTATIONS_REQUIRED")
    part = _ascii_name(part_number)
    with _EXPORT_LOCK, tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "source.step"
        source.write_bytes(data)
        shape = _read_solid(source)
        faces = shape.Faces()
        doc = _new_document()
        D.XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 0.001)
        st = D.XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
        dt = D.XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
        root = st.AddShape(shape.wrapped, False)
        TDataStd.TDataStd_Name.Set_s(root, TCollection.TCollection_ExtendedString(part))
        expected: list[
            tuple[str, Any, tuple[float, ...], tuple[str, tuple[float, ...]]]
        ] = []
        face_signatures: list[tuple[str, tuple[float, ...]] | None] = [None] * len(faces)
        unique_faces: dict[int, bool] = {}

        def face_signature(index: int) -> tuple[str, tuple[float, ...]]:
            if face_signatures[index] is None:
                face_signatures[index] = _face_signature(faces[index])
            signature = face_signatures[index]
            assert signature is not None
            return signature

        for annotation in pmi_annotations:
            if not isinstance(annotation, dict):
                raise ValueError("INVALID_PMI_ANNOTATION")
            index = annotation.get("face_index")
            if type(index) is not int or not 0 <= index < len(faces):
                raise ValueError("PMI_FACE_INDEX_REQUIRED_OR_INVALID")
            face = faces[index]
            signature = face_signature(index)
            if index not in unique_faces:
                unique_faces[index] = sum(_same_face(signature, face_signature(i))
                                          for i in range(len(faces))) == 1
            if not unique_faces[index]:
                raise ValueError("PMI_FACE_SELECTOR_AMBIGUOUS")
            name = TCollection.TCollection_HAsciiString(_ascii_name(annotation.get("feature")))
            label = st.AddSubShape(root, face.wrapped)
            if label.IsNull():
                raise ValueError("PMI_FACE_ASSOCIATION_FAILED")
            kind = annotation.get("type")
            if kind == "DIMENSIONAL_TOLERANCE":
                if annotation.get("tolerance_class"):
                    raise ValueError("PMI_FIT_CLASS_NOT_VERIFIED_USE_NUMERICAL_TOLERANCES")
                dimension = annotation.get("dimension_type")
                if dimension not in ("DIAMETER", "RADIUS") or face.geomType() != "CYLINDER":
                    raise ValueError("PMI_UNSUPPORTED_DIMENSION_GEOMETRY")
                nominal, lower, upper = (_numeric(annotation, k) for k in ("nominal", "lower_mm", "upper_mm"))
                actual = float(face._geomAdaptor().Cylinder().Radius()) * (2 if dimension == "DIAMETER" else 1)
                if nominal <= 0 or not math.isclose(nominal, actual, rel_tol=1e-7, abs_tol=1e-6) or not -nominal < lower <= 0 <= upper or lower == upper:
                    raise ValueError("PMI_DIMENSION_VALUE_OR_TOLERANCE_INVALID")
                typ = (X.XCAFDimTolObjects_DimensionType_Size_Diameter if dimension == "DIAMETER"
                       else X.XCAFDimTolObjects_DimensionType_Size_Radius)
                definition = dt.AddDimension()
                obj = X.XCAFDimTolObjects_DimensionObject()
                obj.SetType(typ)
                obj.SetValue(nominal)
                if not obj.SetLowerTolValue(abs(lower)) or not obj.SetUpperTolValue(upper):
                    raise ValueError("PMI_DIMENSION_TOLERANCE_FAILED")
                obj.SetSemanticName(name)
                D.XCAFDoc_Dimension.Set_s(definition).SetObject(obj)
                dt.SetDimension(label, definition)
                expected.append(("dimension", typ, (nominal, abs(lower), upper), signature))
            elif kind == "GEOMETRIC_TOLERANCE":
                supported = {
                    "FLATNESS": ("PLANE", X.XCAFDimTolObjects_GeomToleranceType_Flatness),
                    "CYLINDRICITY": ("CYLINDER", X.XCAFDimTolObjects_GeomToleranceType_Cylindricity),
                    "CIRCULARITY": ("CYLINDER", X.XCAFDimTolObjects_GeomToleranceType_CircularityOrRoundness),
                }
                characteristic = annotation.get("characteristic")
                if characteristic not in supported or annotation.get("datum"):
                    raise ValueError("PMI_UNSUPPORTED_GEOMETRIC_TOLERANCE")
                surface, typ = supported[characteristic]
                value = _numeric(annotation, "tolerance_value_mm")
                if face.geomType() != surface or value <= 0:
                    raise ValueError("PMI_GEOMETRIC_TOLERANCE_VALUE_OR_FACE_INVALID")
                definition = dt.AddGeomTolerance()
                obj = X.XCAFDimTolObjects_GeomToleranceObject()
                obj.SetType(typ)
                obj.SetValue(value)
                obj.SetSemanticName(name)
                D.XCAFDoc_GeomTolerance.Set_s(definition).SetObject(obj)
                dt.SetGeomTolerance(label, definition)
                expected.append(("geometry", typ, (value,), signature))
            else:
                raise ValueError(f"PMI_SEMANTIC_TYPE_UNSUPPORTED: {kind}")
        writer = STEPCAFControl.STEPCAFControl_Writer()
        previous_schema = Interface.Interface_Static.CVal_s("write.step.schema")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        # Stage on the destination filesystem, so failed transfer or verification
        # never leaves a partially written or mislabelled final STEP file.
        with tempfile.TemporaryDirectory(dir=output_path.parent) as staged:
            target = Path(staged) / "model.step"
            try:
                if not Interface.Interface_Static.SetCVal_s("write.step.schema", "AP242DIS"):
                    raise RuntimeError("AP242_WRITER_UNAVAILABLE")
                writer.SetDimTolMode(True)
                if not writer.Transfer(doc):
                    raise RuntimeError("AP242_TRANSFER_FAILED")
                _normalize_pmi_measures(writer)
                if writer.Write(str(target)) != IFSelect_RetDone:
                    raise RuntimeError("AP242_WRITE_FAILED")
            finally:
                Interface.Interface_Static.SetCVal_s("write.step.schema", previous_schema)
            if AP242_SCHEMA not in target.read_text(encoding="latin-1").split("ENDSEC;", 1)[0]:
                raise RuntimeError("AP242_SCHEMA_MISMATCH")
            _verify_semantic_roundtrip(target, shape, expected, part)
            artifact = target.read_bytes()
            os.replace(target, output_path)
    return {"status": "EXPORTED", "schema": AP242_SCHEMA, "pmi_count": len(expected),
            "source_sha256": digest, "sha256": hashlib.sha256(artifact).hexdigest(),
            "output_path": str(output_path), "byte_size": len(artifact),
            "semantic_roundtrip_verified": True, "feature_names_preserved": False,
            "physical_certification": False}


def _dimensional_tolerance_bounds(entities: Iterable[Any]) -> Iterator[Any]:
    for entity in entities:
        if isinstance(entity, StepShape.StepShape_ToleranceValue):
            yield entity.LowerBound()
            yield entity.UpperBound()


def _normalize_pmi_measures(writer: Any) -> None:
    # OCCT 7.9.3 may assign metres to standalone GDT magnitudes even when
    # the part coordinates and XCAF tolerance values are millimetres. Bind
    # the native measure entity to the existing millimetre unit in the model.
    model = writer.ChangeWriter().Model()
    entities = [model.Value(i) for i in range(1, model.NbEntities() + 1)]
    mm = next((e for e in entities if isinstance(e, StepBasic.StepBasic_SiUnitAndLengthUnit)
               and e.HasPrefix() and e.Prefix() == StepBasic.StepBasic_spMilli
               and e.Name() == StepBasic.StepBasic_sunMetre), None)
    if mm is None:
        raise RuntimeError("AP242_MM_UNIT_NOT_FOUND")
    unit = StepBasic.StepBasic_Unit()
    unit.SetValue(mm)
    for entity in entities:
        if isinstance(entity, StepDimTol.StepDimTol_GeometricTolerance):
            entity.Magnitude().SetUnitComponent(unit)

    # OCCT 7.9.3 loses the SELECT type name when stripping POSITIVE_ from a size bound.
    for bound in _dimensional_tolerance_bounds(entities):
        value = StepBasic.StepBasic_MeasureValueMember()
        if not value.SetName("LENGTH_MEASURE"):
            raise RuntimeError("AP242_LENGTH_MEASURE_UNAVAILABLE")
        value.SetReal(bound.ValueComponent())
        bound.SetValueComponentMember(value)
        bound.SetUnitComponent(unit)


def _verify_semantic_roundtrip(
    path: Path,
    source: cq.Shape,
    expected: list[tuple[str, Any, tuple[float, ...], tuple[str, tuple[float, ...]]]],
    part_number: str,
) -> None:
    text = path.read_text(encoding="latin-1")
    escaped_part = part_number.replace("'", "''")
    if f"PRODUCT('{escaped_part}'" not in text:
        raise RuntimeError("AP242_PART_NUMBER_ROUNDTRIP_MISMATCH")
    reader = STEPCAFControl.STEPCAFControl_Reader()
    reader.SetGDTMode(True)
    doc = _new_document()
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.Transfer(doc):
        raise RuntimeError("AP242_READBACK_FAILED")
    model = reader.Reader().StepModel()
    entities = (model.Value(i) for i in range(1, model.NbEntities() + 1))
    for bound in _dimensional_tolerance_bounds(entities):
        member = bound.ValueComponentMember()
        if member is None or member.Name() != "LENGTH_MEASURE":
            raise RuntimeError("AP242_DIMENSION_TOLERANCE_MEASURE_INVALID")
    dt = D.XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    observed = []
    for kind, get_labels, cls in (("dimension", dt.GetDimensionLabels, D.XCAFDoc_Dimension),
                                  ("geometry", dt.GetGeomToleranceLabels, D.XCAFDoc_GeomTolerance)):
        labels = TDF.TDF_LabelSequence()
        get_labels(labels)
        for index in range(1, labels.Length() + 1):
            label = labels.Value(index)
            obj = cls.Set_s(label).GetObject()
            first, second = TDF.TDF_LabelSequence(), TDF.TDF_LabelSequence()
            if not dt.GetRefShapeLabel_s(label, first, second) or first.Length() != 1 or second.Length() != 0:
                raise RuntimeError("AP242_FACE_ASSOCIATION_LOST")
            face = cq.Shape.cast(D.XCAFDoc_ShapeTool.GetShape_s(first.Value(1)))
            values = ((obj.GetValue(), obj.GetLowerTolValue(), obj.GetUpperTolValue())
                      if kind == "dimension" else (obj.GetValue(),))
            observed.append((kind, obj.GetType(), values, _face_signature(face)))
    remaining = list(observed)
    for kind, typ, expected_values, signature in expected:
        match = next((i for i, (k, t, v, s) in enumerate(remaining)
                      if k == kind and t == typ and _same_face(signature, s)
                      and len(v) == len(expected_values) and all(
                          math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
                          for a, b in zip(expected_values, v, strict=True))), None)
        if match is None:
            raise RuntimeError("AP242_PMI_ROUNDTRIP_MISMATCH")
        remaining.pop(match)
    if remaining:
        raise RuntimeError("AP242_PMI_ROUNDTRIP_UNEXPECTED_ENTITIES")
    imported = _read_solid(path)
    tolerance = max(1e-6, float(source.Volume()) * 1e-8)
    difference = abs(float(source.cut(imported).Volume())) + abs(float(imported.cut(source).Volume()))
    if not math.isfinite(difference) or difference > tolerance:
        raise RuntimeError("AP242_GEOMETRY_ROUNDTRIP_MISMATCH")
