"""Input model I/O adapters."""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Protocol

import numpy as np

from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import (
    SourceBoundaryFace,
    SourceJoint,
    SourceModel,
    SourceSolid,
)
from rockblocks.geometry.shapes import (
    circle_to_polygon_region,
    ellipse_to_polygon_region,
    rectangle_to_polygon_region,
    tunnel_profile_to_solid,
)


class ModelReader(Protocol):
    def read(
        self,
        path: Path,
    ) -> OperationResult[SourceModel]:
        ...


@dataclass(frozen=True, slots=True)
class ModelInputBundle:
    source_model: SourceModel
    excavation_requests: tuple[ExcavationRequest, ...] = ()
    build_order: str | None = None

    @property
    def source(self) -> SourceModel:
        return self.source_model

    @property
    def excavations(self) -> tuple[ExcavationRequest, ...]:
        return self.excavation_requests


def _failed(stage: str, code: str, message: str) -> OperationResult:
    return OperationResult.stop(
        OperationStatus.FAILED,
        diagnostics=(
            Diagnostic(
                code=code,
                severity=Severity.ERROR,
                stage=stage,
                message=message,
            ),
        ),
    )


def _mapping(value: object) -> Mapping[str, object] | None:
    return value if isinstance(value, dict) else None


def _finite_float(name: str, value: object) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def _segment_count(name: str, value: object) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    if isinstance(value, str):
        text = value.strip()
        if not text or (text[0] in "+-" and not text[1:].isdigit()) or (text[0] not in "+-" and not text.isdigit()):
            raise ValueError(f"{name} must be an integer")
        result = int(text)
    elif isinstance(value, int):
        result = int(value)
    else:
        raise ValueError(f"{name} must be an integer")
    if result < 3:
        raise ValueError(f"{name} must be an integer of at least 3")
    return result


def _required_float(mapping: Mapping[str, object], name: str) -> float:
    if name not in mapping:
        raise ValueError(f"Missing required field: {name}")
    return _finite_float(name, mapping[name])


def _alias_float(
    mapping: Mapping[str, object],
    names: tuple[str, ...],
    *,
    required: bool = False,
) -> float | None:
    present = [(name, mapping[name]) for name in names if name in mapping]
    if not present:
        if required:
            raise ValueError(f"Missing required field: {'/'.join(names)}")
        return None
    first_name, first_value = present[0]
    result = _finite_float(first_name, first_value)
    for name, value in present[1:]:
        other = _finite_float(name, value)
        if other != result:
            raise ValueError(f"Conflicting values for {name} and {first_name}")
    return result


def _resolved_unit(payload: Mapping[str, object]) -> str:
    candidates = (
        payload.get("length_unit"),
        payload.get("unit"),
    )
    units = payload.get("units")
    if isinstance(units, dict):
        candidates += (units.get("length"), units.get("length_unit"))
    explicit = [value for value in candidates if value is not None]
    if explicit:
        value = str(explicit[0]).lower()
        if value not in {"m", "mm", "cm"}:
            raise ValueError(f"Unsupported length unit: {value}")
        for other in explicit[1:]:
            if str(other).lower() != value:
                raise ValueError("Conflicting length unit declarations")
        return value

    geometry = _mapping(payload.get("geometry"))
    if geometry is not None:
        geometry_unit = geometry.get("length_unit") or geometry.get("unit")
        if geometry_unit is not None:
            value = str(geometry_unit).lower()
            if value not in {"m", "mm", "cm"}:
                raise ValueError(f"Unsupported length unit: {value}")
            return value

    domain = _mapping(payload.get("domain"))
    if domain is None and geometry is not None:
        domain = _mapping(geometry.get("domain"))
    tunnel = _mapping(payload.get("tunnel"))
    if tunnel is None and geometry is not None:
        tunnel = _mapping(geometry.get("tunnel"))
    is_dlo = (
        domain is not None
        and tunnel is not None
        and (
            "known_joints" in payload
            or "known_joints" in geometry
            or "jointsets" in payload
            or "jointsets" in geometry
        )
    )
    if is_dlo:
        return "m"
    raise ValueError("Missing required length unit")


def _right_handed_frame(
    origin: np.ndarray,
    normal: np.ndarray,
) -> LocalFrame:
    norm = float(np.linalg.norm(normal))
    if norm <= 1e-15:
        raise ValueError("Joint normal must be non-zero")
    n = np.asarray(normal, dtype=np.float64) / norm
    reference = (
        np.array((0.0, 0.0, 1.0), dtype=np.float64)
        if abs(n[2]) < 0.9
        else np.array((1.0, 0.0, 0.0), dtype=np.float64)
    )
    u = reference - float(np.dot(reference, n)) * n
    u_norm = float(np.linalg.norm(u))
    if u_norm <= 1e-15:
        raise ValueError("Could not construct joint frame")
    u /= u_norm
    v = np.cross(n, u)
    v /= np.linalg.norm(v)
    basis = np.column_stack((u, v, n)).astype(np.float64, copy=True)
    basis.setflags(write=False)
    origin_array = np.asarray(origin, dtype=np.float64).copy()
    origin_array.setflags(write=False)
    return LocalFrame(origin_xyz=origin_array, basis_xyz=basis)


def _normal_from_payload(payload: Mapping[str, object]) -> np.ndarray:
    orientation = _mapping(payload.get("orientation"))
    if orientation is not None:
        payload = {**payload, **orientation}
    normal = payload.get("normal")
    if normal is None:
        normal = payload.get("normal_xyz")
    if isinstance(normal, (list, tuple, np.ndarray)) and len(normal) == 3:
        result = np.asarray(normal, dtype=np.float64)
        if not np.all(np.isfinite(result)):
            raise ValueError("normal_xyz must contain finite coordinates")
    else:
        nx = payload.get("nx")
        ny = payload.get("ny")
        nz = payload.get("nz")
        if nx is not None or ny is not None or nz is not None:
            if nx is None or ny is None or nz is None:
                raise ValueError("A normal requires nx, ny, and nz")
            result = np.array(
                (
                    _finite_float("nx", nx),
                    _finite_float("ny", ny),
                    _finite_float("nz", nz),
                ),
                dtype=np.float64,
            )
        else:
            dip = payload.get("dip_deg")
            dd = payload.get("dip_direction_deg")
            if dip is None and "dip" in payload:
                dip = payload["dip"]
            if dd is None and "dip_direction" in payload:
                dd = payload["dip_direction"]
            if dip is None or dd is None:
                raise ValueError(
                    "Joint requires dip/dip_direction or normal/nx/ny/nz"
                )
            dip_radians = math.radians(_finite_float("dip_deg", dip))
            dd_radians = math.radians(
                _finite_float("dip_direction_deg", dd)
            )
            if dip_radians < 0.0 or dip_radians > math.pi / 2.0:
                raise ValueError("dip_deg must be between 0 and 90 degrees")
            result = np.array(
                (
                    -math.sin(dd_radians) * math.sin(dip_radians),
                    -math.cos(dd_radians) * math.sin(dip_radians),
                    math.cos(dip_radians),
                ),
                dtype=np.float64,
            )
    norm = float(np.linalg.norm(result))
    if norm <= 1e-15:
        raise ValueError("Joint normal must be non-zero")
    return result / norm


def _box_solid(payload: Mapping[str, object], solid_id: str = "box") -> SourceSolid:
    def box_bounds() -> tuple[float, float, float, float, float, float]:
        min_point = payload.get("min_xyz")
        if min_point is None:
            min_point = payload.get("min")
        max_point = payload.get("max_xyz")
        if max_point is None:
            max_point = payload.get("max")
        if isinstance(min_point, (list, tuple, np.ndarray)) and len(min_point) == 3:
            if not isinstance(max_point, (list, tuple, np.ndarray)) or len(max_point) != 3:
                raise ValueError("Box requires matching min_xyz and max_xyz")
            min_values = np.asarray(min_point, dtype=np.float64)
            max_values = np.asarray(max_point, dtype=np.float64)
            if not np.all(np.isfinite(min_values)) or not np.all(np.isfinite(max_values)):
                raise ValueError("Box bounds must contain finite coordinates")
            x_min = float(min_values[0])
            y_min = float(min_values[1])
            z_min = float(min_values[2])
            x_max = float(max_values[0])
            y_max = float(max_values[1])
            z_max = float(max_values[2])
            if x_max <= x_min or y_max <= y_min or z_max <= z_min:
                raise ValueError("Box dimensions must be positive")
            return x_min, x_max, y_min, y_max, z_min, z_max
        x_min = _alias_float(payload, ("x_min", "min_x"))
        y_min = _alias_float(payload, ("y_min", "min_y"))
        z_min = _alias_float(payload, ("z_min", "min_z"))
        x_length = _alias_float(payload, ("x_length", "length_x", "size_x"))
        y_length = _alias_float(payload, ("y_length", "length_y", "size_y"))
        z_length = _alias_float(payload, ("z_length", "length_z", "size_z"))
        x_max_value = _alias_float(payload, ("x_max", "max_x"))
        y_max_value = _alias_float(payload, ("y_max", "max_y"))
        z_max_value = _alias_float(payload, ("z_max", "max_z"))

        if x_min is not None and y_min is not None and z_min is not None:
            if x_max_value is not None and y_max_value is not None and z_max_value is not None:
                x_max = x_max_value
                y_max = y_max_value
                z_max = z_max_value
            elif x_length is not None and y_length is not None and z_length is not None:
                x_max = x_min + x_length
                y_max = y_min + y_length
                z_max = z_min + z_length
            else:
                raise ValueError("Box requires max or length on all three axes")
        elif x_length is not None and y_length is not None and z_length is not None:
            x_min = payload.get("origin_x", payload.get("center_x", 0.0))
            y_min = payload.get("origin_y", payload.get("center_y", 0.0))
            z_min = payload.get("origin_z", payload.get("center_z", 0.0))
            x_min = _finite_float("origin_x", x_min)
            y_min = _finite_float("origin_y", y_min)
            z_min = _finite_float("origin_z", z_min)
            x_max = x_min + x_length
            y_max = y_min + y_length
            z_max = z_min + z_length
        else:
            raise ValueError("Missing box domain bounds")
        if x_max <= x_min or y_max <= y_min or z_max <= z_min:
            raise ValueError("Box dimensions must be positive")
        return x_min, x_max, y_min, y_max, z_min, z_max

    x_min, x_max, y_min, y_max, z_min, z_max = box_bounds()
    faces: list[SourceBoundaryFace] = []
    specifications = (
        (
            "X_MIN",
            np.array((-1.0, 0.0, 0.0)),
            np.array(((x_min, y_min, z_min), (x_min, y_min, z_max), (x_min, y_max, z_max), (x_min, y_max, z_min))),
        ),
        (
            "X_MAX",
            np.array((1.0, 0.0, 0.0)),
            np.array(((x_max, y_min, z_min), (x_max, y_max, z_min), (x_max, y_max, z_max), (x_max, y_min, z_max))),
        ),
        (
            "Y_MIN",
            np.array((0.0, -1.0, 0.0)),
            np.array(((x_min, y_min, z_min), (x_max, y_min, z_min), (x_max, y_min, z_max), (x_min, y_min, z_max))),
        ),
        (
            "Y_MAX",
            np.array((0.0, 1.0, 0.0)),
            np.array(((x_min, y_max, z_min), (x_min, y_max, z_max), (x_max, y_max, z_max), (x_max, y_max, z_min))),
        ),
        (
            "Z_MIN",
            np.array((0.0, 0.0, -1.0)),
            np.array(((x_min, y_min, z_min), (x_min, y_max, z_min), (x_max, y_max, z_min), (x_max, y_min, z_min))),
        ),
        (
            "Z_MAX",
            np.array((0.0, 0.0, 1.0)),
            np.array(((x_min, y_min, z_max), (x_max, y_min, z_max), (x_max, y_max, z_max), (x_min, y_max, z_max))),
        ),
    )
    for suffix, hint, points in specifications:
        faces.append(_polygon_boundary_face(f"{solid_id}_{suffix}", points, hint))
    return SourceSolid(boundary_faces=tuple(faces))


def _polygon_boundary_face(
    source_id: str,
    points_xyz: np.ndarray,
    normal_hint: np.ndarray | None = None,
) -> SourceBoundaryFace:
    points = np.asarray(points_xyz, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 3:
        raise ValueError("Boundary face must contain at least three XYZ points")
    if not np.all(np.isfinite(points)):
        raise ValueError("Boundary face contains non-finite coordinates")
    normal = np.sum(
        np.cross(points, np.roll(points, -1, axis=0)),
        axis=0,
    )
    norm = float(np.linalg.norm(normal))
    if norm <= 1e-15:
        raise ValueError("Boundary face is degenerate")
    normal /= norm
    if normal_hint is not None and float(np.dot(normal, normal_hint)) < 0.0:
        points = points[::-1].copy()
        normal = -normal
    frame = _right_handed_frame(points[0], normal)
    outer_uv = (points - frame.origin_xyz) @ frame.basis_xyz[:, :2]
    outer_uv.setflags(write=False)
    return SourceBoundaryFace(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=frame,
            outer_loop_uv=outer_uv,
        ),
    )


def _get_joint_records(payload: Mapping[str, object]) -> tuple[Mapping[str, object], ...]:
    geometry = _mapping(payload.get("geometry"))
    names = (
        "joints",
        "fractures",
        "known_joints",
        "manual_joints",
    )
    for name in names:
        value = payload.get(name)
        if value is not None:
            if not isinstance(value, list):
                raise ValueError(f"{name} must be a list")
            return tuple(record for record in value if isinstance(record, dict))
    if geometry is not None:
        for name in names:
            value = geometry.get(name)
            if value is not None:
                if not isinstance(value, list):
                    raise ValueError(f"{name} must be a list")
                return tuple(record for record in value if isinstance(record, dict))
    return ()


def _joint_from_payload(
    payload: Mapping[str, object],
    *,
    index: int,
) -> SourceJoint:
    source_id = payload.get("source_id") or payload.get("joint_id") or payload.get("id")
    if source_id is None:
        source_id = payload.get("name")
    if source_id is None:
        source_id = f"J{index:04d}"
    source_id_text = str(source_id)
    if not source_id_text:
        raise ValueError("Joint source_id must not be empty")

    center = payload.get("center")
    if isinstance(center, (list, tuple, np.ndarray)) and len(center) == 3:
        center_xyz = np.asarray(center, dtype=np.float64)
    else:
        center_xyz_value = payload.get("center_xyz")
        if isinstance(center_xyz_value, (list, tuple, np.ndarray)) and len(center_xyz_value) == 3:
            center_xyz = np.asarray(center_xyz_value, dtype=np.float64)
        else:
            center_xyz = np.array(
                (
                    _required_float(payload, "center_x")
                    if "center_x" in payload
                    else _alias_float(payload, ("x",), required=True),
                    _required_float(payload, "center_y")
                    if "center_y" in payload
                    else _alias_float(payload, ("y",), required=True),
                    _required_float(payload, "center_z")
                    if "center_z" in payload
                    else _alias_float(payload, ("z",), required=True),
                ),
                dtype=np.float64,
            )
    if not np.all(np.isfinite(center_xyz)):
        raise ValueError("Joint center must contain finite coordinates")

    normal = _normal_from_payload(payload)
    frame = _right_handed_frame(center_xyz, normal)
    shape = str(payload.get("shape", "")).lower()
    if not shape:
        if "outer_loop_uv" in payload or "outer_loop" in payload or "points_uv" in payload:
            shape = "polygon"
        elif "radius" in payload or "radius_m" in payload:
            shape = "circle"
        elif "semi_major" in payload or "semi_major_m" in payload:
            shape = "ellipse"
        elif "width" in payload or "width_m" in payload:
            shape = "rectangle"
        else:
            raise ValueError("Joint shape is missing")

    property_ref = payload.get("property_ref")
    if property_ref is not None:
        property_ref = str(property_ref)

    if shape in {"circle", "disc", "disk"}:
        radius = _alias_float(
            payload,
            ("radius", "radius_m"),
            required=True,
        )
        segments = _segment_count(
            "segments",
            payload.get("segments", payload.get("n_sides", 32)),
        )
        region = circle_to_polygon_region(frame, radius, segments)
    elif shape in {"ellipse", "elliptical"}:
        major = _alias_float(payload, ("semi_major", "semi_major_m", "a"), required=True)
        minor = _alias_float(payload, ("semi_minor", "semi_minor_m", "b"), required=True)
        segments = _segment_count(
            "segments",
            payload.get("segments", payload.get("n_sides", 32)),
        )
        region = ellipse_to_polygon_region(frame, major, minor, segments)
    elif shape in {"rectangle", "rect"}:
        width = _alias_float(payload, ("width", "width_m"), required=True)
        height = _alias_float(payload, ("height", "height_m"), required=True)
        region = rectangle_to_polygon_region(frame, width, height)
    elif shape in {"polygon", "poly"}:
        outer = payload.get("outer_loop_uv")
        if outer is None:
            outer = payload.get("outer_loop")
        if outer is None:
            outer = payload.get("points_uv")
        if isinstance(outer, list):
            outer_uv = np.asarray(outer, dtype=np.float64)
        else:
            points_xyz = payload.get("points_xyz")
            if points_xyz is None:
                points_xyz = payload.get("vertices_xyz")
            if not isinstance(points_xyz, list):
                raise ValueError("Polygon joint requires outer_loop_uv or points_xyz")
            points_xyz_array = np.asarray(points_xyz, dtype=np.float64)
            if points_xyz_array.ndim != 2 or points_xyz_array.shape[1] != 3:
                raise ValueError("Polygon joint points_xyz must have XYZ rows")
            outer_uv = (points_xyz_array - frame.origin_xyz) @ frame.basis_xyz[:, :2]
        if outer_uv.ndim != 2 or outer_uv.shape[1] != 2 or outer_uv.shape[0] < 3:
            raise ValueError("Polygon outer loop must contain at least three UV points")
        if not np.all(np.isfinite(outer_uv)):
            raise ValueError("Polygon outer loop contains non-finite coordinates")
        outer_uv.setflags(write=False)
        region = PolygonRegion(frame=frame, outer_loop_uv=outer_uv)
    else:
        raise ValueError(f"Unsupported joint shape: {shape}")

    return SourceJoint(
        source_id=SourceId(source_id_text),
        region=region,
        property_ref=property_ref,
    )


def _boundary_faces_from_payload(
    payload: Mapping[str, object],
) -> SourceSolid:
    geometry = _mapping(payload.get("geometry"))
    candidates: tuple[object, ...] = (
        payload.get("boundary_faces"),
        payload.get("exterior_faces"),
        payload.get("exterior"),
        payload.get("solid"),
        geometry.get("boundary_faces") if geometry is not None else None,
        geometry.get("exterior_faces") if geometry is not None else None,
    )
    for candidate in candidates:
        if candidate is None:
            continue
        if isinstance(candidate, list):
            faces: list[SourceBoundaryFace] = []
            for index, item in enumerate(candidate):
                if not isinstance(item, dict):
                    raise ValueError("Each boundary face must be an object")
                source_id = item.get("source_id") or item.get("id") or f"B{index:04d}"
                points = item.get("points_xyz")
                if points is None:
                    points = item.get("vertices_xyz")
                if points is None:
                    points = item.get("outer_loop_xyz")
                if not isinstance(points, list):
                    raise ValueError("Boundary face requires points_xyz")
                hint = item.get("normal_xyz")
                hint_array = (
                    np.asarray(hint, dtype=np.float64)
                    if isinstance(hint, list) and len(hint) == 3
                    else None
                )
                faces.append(
                    _polygon_boundary_face(
                        str(source_id),
                        np.asarray(points, dtype=np.float64),
                        hint_array,
                    )
                )
            if not faces:
                raise ValueError("Boundary face list must not be empty")
            return SourceSolid(boundary_faces=tuple(faces))
        if isinstance(candidate, dict):
            if "boundary_faces" in candidate or "faces" in candidate:
                nested = candidate.get("boundary_faces") or candidate.get("faces")
                if isinstance(nested, list):
                    return _boundary_faces_from_payload({"boundary_faces": nested})
        raise ValueError("Boundary exterior has an unsupported type")

    for name in ("box", "box3d", "domain"):
        candidate = payload.get(name)
        if candidate is None and geometry is not None:
            candidate = geometry.get(name)
        if isinstance(candidate, dict):
            return _box_solid(candidate)
    raise ValueError("Missing rock exterior (domain, box, or boundary_faces)")


def _source_model_from_payload(payload: Mapping[str, object]) -> SourceModel:
    length_unit = _resolved_unit(payload)
    solid = _boundary_faces_from_payload(payload)
    records = _get_joint_records(payload)
    joints: list[SourceJoint] = []
    source_ids: set[str] = set()
    boundary_ids = {
        str(face.source_id)
        for face in solid.boundary_faces
    }
    for index, record in enumerate(records):
        joint = _joint_from_payload(record, index=index)
        source_id = str(joint.source_id)
        if source_id in source_ids:
            raise ValueError(f"Duplicate joint source_id: {source_id}")
        if source_id in boundary_ids:
            raise ValueError(f"Source ID collision between boundary and joint: {source_id}")
        source_ids.add(source_id)
        joints.append(joint)
    boundary_duplicates = {
        source_id
        for source_id in boundary_ids
        if list(str(face.source_id) for face in solid.boundary_faces).count(source_id) > 1
    }
    if boundary_duplicates:
        raise ValueError(
            f"Duplicate boundary source_id: {sorted(boundary_duplicates)[0]}"
        )

    case_name = payload.get("case_name")
    metadata: dict[str, str] = {}
    if case_name is not None:
        metadata["case_name"] = str(case_name)
    metadata["input_format"] = "json"
    return SourceModel(
        solid=solid,
        joints=tuple(joints),
        length_unit=length_unit,
        metadata=metadata,
    )


def _excavation_records(payload: Mapping[str, object]) -> tuple[Mapping[str, object], ...]:
    geometry = _mapping(payload.get("geometry"))
    candidates = (
        payload.get("excavation_sequence"),
        payload.get("excavation_stages"),
        payload.get("excavations"),
        payload.get("stages"),
        geometry.get("excavation_sequence") if geometry is not None else None,
        geometry.get("excavation_stages") if geometry is not None else None,
        geometry.get("excavations") if geometry is not None else None,
        geometry.get("tunnel") if geometry is not None else None,
        payload.get("tunnel"),
    )
    for candidate in candidates:
        if candidate is None:
            continue
        if isinstance(candidate, list):
            records = tuple(record for record in candidate if isinstance(record, dict))
            if len(records) != len(candidate):
                raise ValueError("Excavation stages must be objects")
            return records
        if isinstance(candidate, dict):
            stages = candidate.get("stages")
            if isinstance(stages, list):
                records = tuple(record for record in stages if isinstance(record, dict))
                if len(records) != len(stages):
                    raise ValueError("Excavation stages must be objects")
                return records
            return (candidate,)
    return ()


def _excavation_requests_from_payload(
    payload: Mapping[str, object],
) -> tuple[ExcavationRequest, ...]:
    length_unit = _resolved_unit(payload)
    records = _excavation_records(payload)
    if not records:
        return ()
    requests: list[ExcavationRequest] = []
    seen_stage_ids: set[str] = set()
    for index, record in enumerate(records):
        stage_id = record.get("stage_id") or record.get("id") or f"stage_{index + 1:03d}"
        stage_id_text = str(stage_id)
        if not stage_id_text:
            raise ValueError("Excavation stage_id must not be empty")
        if stage_id_text in seen_stage_ids:
            raise ValueError(f"Duplicate excavation stage_id: {stage_id_text}")
        seen_stage_ids.add(stage_id_text)

        profile = record.get("tunnel_polygon_xz_m")
        if profile is None:
            profile = record.get("polygon_2d_m")
        if profile is None:
            profile = record.get("tunnel_polygon_xz")
        if profile is None:
            profile = record.get("profile_xz_m")
        if profile is None:
            profile = record.get("polygon_xz_m")

        length = _alias_float(record, ("length", "length_m", "tunnel_length_m"), required=True)
        axis = record.get("axis", "z")
        if not isinstance(axis, (str, list, tuple, np.ndarray)):
            raise ValueError("Tunnel axis must be a name or XYZ vector")
        axis_angle = _alias_float(record, ("axis_angle_deg",), required=False)
        if axis_angle is None:
            axis_angle = 0.0

        center = record.get("center")
        center_xyz: tuple[float, float, float] | None = None
        if isinstance(center, (list, tuple, np.ndarray)) and len(center) == 3:
            center_xyz = (
                _finite_float("center_x", center[0]),
                _finite_float("center_y", center[1]),
                _finite_float("center_z", center[2]),
            )
        center_x = _alias_float(record, ("center_x",), required=False)
        center_y = _alias_float(record, ("center_y",), required=False)
        center_z = _alias_float(record, ("center_z",), required=False)
        if center_xyz is None:
            center_xyz = (
                0.0 if center_x is None else center_x,
                0.0 if center_y is None else center_y,
                0.0 if center_z is None else center_z,
            )

        try:
            if profile is not None:
                excavation_solid = tunnel_profile_to_solid(
                    tunnel_polygon_xz_m=np.asarray(profile, dtype=np.float64),
                    length=length,
                    axis=axis,
                    axis_angle_deg=axis_angle,
                    center=center_xyz,
                )
            else:
                radius = _alias_float(record, ("radius", "radius_m"), required=True)
                n_sides = record.get("n_sides", record.get("segments"))
                n_sides = _segment_count("n_sides", n_sides)
                excavation_solid = tunnel_profile_to_solid(
                    radius=radius,
                    n_sides=n_sides,
                    length=length,
                    axis=axis,
                    axis_angle_deg=axis_angle,
                    center=center_xyz,
                )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid excavation stage {stage_id_text}: {exc}") from exc

        origin_shift = record.get("origin_shift_xyz")
        shift_xyz: tuple[float, float, float] | None = None
        if isinstance(origin_shift, (list, tuple, np.ndarray)):
            if len(origin_shift) != 3:
                raise ValueError("origin_shift_xyz must contain three coordinates")
            shift_xyz = (
                _finite_float("origin_shift_xyz[0]", origin_shift[0]),
                _finite_float("origin_shift_xyz[1]", origin_shift[1]),
                _finite_float("origin_shift_xyz[2]", origin_shift[2]),
            )
        requests.append(
            ExcavationRequest(
                stage_id=stage_id_text,
                excavation_solid=excavation_solid,
                length_unit=length_unit,
                origin_shift_xyz=shift_xyz,
            )
        )
    return tuple(requests)


class JsonModelReader:
    """Read JSON rock models and optional sequential tunnel stages."""

    def read(self, path: Path) -> OperationResult[SourceModel]:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return _failed(
                "adapters.input.model_io",
                "MODEL_FILE_READ_FAILED",
                f"Could not read JSON model {path}: {exc}",
            )
        if not isinstance(payload, dict):
            return _failed(
                "adapters.input.model_io",
                "INVALID_MODEL_SCHEMA",
                "JSON model root must be an object",
            )
        try:
            source = _source_model_from_payload(payload)
        except (TypeError, ValueError) as exc:
            return _failed(
                "adapters.input.model_io",
                "INVALID_MODEL_INPUT",
                str(exc),
            )
        return OperationResult.ok(source)

    def read_bundle(self, path: Path) -> OperationResult[ModelInputBundle]:
        source_result = self.read(path)
        if not source_result.is_success or source_result.value is None:
            return OperationResult.stop(
                source_result.status,
                diagnostics=source_result.diagnostics,
                artifact_refs=source_result.artifact_refs,
            )
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            excavations = _excavation_requests_from_payload(payload)
            build_order = payload.get("build_order")
            if build_order is None:
                geometry = _mapping(payload.get("geometry"))
                if geometry is not None:
                    build_order = geometry.get("build_order")
            if build_order is not None:
                build_order = str(build_order).lower()
                if build_order not in {"joints_then_tunnel", "tunnel_then_joints"}:
                    raise ValueError(
                        f"Unsupported build_order: {build_order}"
                    )
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            return _failed(
                "adapters.input.model_io",
                "INVALID_MODEL_INPUT",
                str(exc),
            )
        return OperationResult.ok(
            ModelInputBundle(
                source_model=source_result.value,
                excavation_requests=excavations,
                build_order=build_order,
            )
        )

    def read_excavation_sequence(
        self,
        path: Path,
    ) -> OperationResult[tuple[ExcavationRequest, ...]]:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return _failed(
                "adapters.input.model_io",
                "MODEL_FILE_READ_FAILED",
                f"Could not read excavation JSON {path}: {exc}",
            )
        if not isinstance(payload, dict):
            return _failed(
                "adapters.input.model_io",
                "INVALID_MODEL_SCHEMA",
                "JSON model root must be an object",
            )
        try:
            requests = _excavation_requests_from_payload(payload)
        except (TypeError, ValueError) as exc:
            return _failed(
                "adapters.input.model_io",
                "INVALID_MODEL_INPUT",
                str(exc),
            )
        return OperationResult.ok(requests)

    def read_scenario(self, path: Path) -> OperationResult[ModelInputBundle]:
        return self.read_bundle(path)


StructuredJsonModelReader = JsonModelReader
DloJsonModelReader = JsonModelReader
DloModelReader = JsonModelReader


class CsvJointReader:
    """Read a flat joint table, optionally using a base rock model."""

    def __init__(
        self,
        *,
        base_source_model: SourceModel | None = None,
        length_unit: str | None = None,
        exterior: Mapping[str, object] | None = None,
    ) -> None:
        if length_unit is not None and length_unit not in {"m", "mm", "cm"}:
            raise ValueError(f"Unsupported length unit: {length_unit}")
        self._base_source_model = base_source_model
        self._length_unit = length_unit
        self._exterior = exterior

    def read(self, path: Path) -> OperationResult[SourceModel]:
        try:
            with Path(path).open("r", encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream)
                if reader.fieldnames is None:
                    return _failed(
                        "adapters.input.model_io",
                        "INVALID_CSV_SCHEMA",
                        "CSV file has no header",
                    )
                rows = list(reader)
        except (OSError, csv.Error) as exc:
            return _failed(
                "adapters.input.model_io",
                "MODEL_FILE_READ_FAILED",
                f"Could not read CSV joint table {path}: {exc}",
            )

        length_unit = self._length_unit
        if length_unit is None and self._base_source_model is not None:
            length_unit = self._base_source_model.length_unit
        exterior_payload: Mapping[str, object] | None = self._exterior
        try:
            if self._base_source_model is not None:
                solid = self._base_source_model.solid
            elif exterior_payload is not None:
                solid = _boundary_faces_from_payload(dict(exterior_payload))
                if length_unit is None:
                    length_unit = _resolved_unit(dict(exterior_payload))
            else:
                fieldnames = set(reader.fieldnames or ())
                has_domain = {
                    "x_min",
                    "y_min",
                    "z_min",
                    "x_length",
                    "y_length",
                    "z_length",
                }.issubset(fieldnames)
                if not has_domain:
                    raise ValueError(
                        "CSV joint reader requires base_source_model, exterior, or complete domain columns"
                    )
                first = rows[0] if rows else {}
                domain_payload = {
                    name: first[name]
                    for name in (
                        "x_min",
                        "y_min",
                        "z_min",
                        "x_length",
                        "y_length",
                        "z_length",
                        "x_max",
                        "y_max",
                        "z_max",
                    )
                    if name in first
                }
                solid = _box_solid(domain_payload)

            joints: list[SourceJoint] = []
            source_ids: set[str] = set()
            for index, row in enumerate(rows):
                row_payload = {key: value for key, value in row.items() if value not in (None, "")}
                if length_unit is None:
                    csv_unit = row_payload.get("length_unit") or row_payload.get("unit")
                    if csv_unit is not None:
                        length_unit = str(csv_unit).lower()
                    elif {
                        "center_x",
                        "center_y",
                        "center_z",
                        "dip_deg",
                        "dip_direction_deg",
                        "radius",
                    }.issubset(set(row_payload)):
                        length_unit = "m"
                    else:
                        raise ValueError("Missing required length unit")
                row_unit = row_payload.get("length_unit") or row_payload.get("unit")
                if row_unit is not None:
                    row_unit_text = str(row_unit).lower()
                    if row_unit_text not in {"m", "mm", "cm"}:
                        raise ValueError(f"Unsupported length unit: {row_unit_text}")
                    if length_unit != row_unit_text:
                        raise ValueError(
                            f"Conflicting length unit declarations: {length_unit} and {row_unit_text}"
                        )
                if length_unit not in {"m", "mm", "cm"}:
                    raise ValueError(f"Unsupported length unit: {length_unit}")
                joint = _joint_from_payload(row_payload, index=index)
                source_id = str(joint.source_id)
                if source_id in source_ids:
                    raise ValueError(f"Duplicate joint source_id: {source_id}")
                source_ids.add(source_id)
                joints.append(joint)
            if length_unit is None:
                raise ValueError("Missing required length unit")
        except (TypeError, ValueError) as exc:
            return _failed(
                "adapters.input.model_io",
                "INVALID_MODEL_INPUT",
                str(exc),
            )

        metadata = {"input_format": "csv"}
        if self._base_source_model is not None:
            metadata.update(
                {
                    key: value
                    for key, value in self._base_source_model.metadata.items()
                }
            )
        return OperationResult.ok(
            SourceModel(
                solid=solid,
                joints=tuple(joints),
                length_unit=length_unit,
                metadata=metadata,
            )
        )


CSVJointReader = CsvJointReader
CSVModelReader = CsvJointReader


class FileModelReader:
    """Dispatch JSON and CSV model inputs."""

    def __init__(
        self,
        *,
        base_source_model: SourceModel | None = None,
        length_unit: str | None = None,
        exterior: Mapping[str, object] | None = None,
    ) -> None:
        self._base_source_model = base_source_model
        self._length_unit = length_unit
        self._exterior = exterior

    def read(self, path: Path) -> OperationResult[SourceModel]:
        suffix = Path(path).suffix.lower()
        if suffix == ".json":
            return JsonModelReader().read(Path(path))
        if suffix == ".csv":
            return CsvJointReader(
                base_source_model=self._base_source_model,
                length_unit=self._length_unit,
                exterior=self._exterior,
            ).read(Path(path))
        return _failed(
            "adapters.input.model_io",
            "UNSUPPORTED_MODEL_FORMAT",
            f"Unsupported model input format: {suffix or '(none)'}",
        )

    def read_bundle(self, path: Path) -> OperationResult[ModelInputBundle]:
        suffix = Path(path).suffix.lower()
        if suffix == ".json":
            return JsonModelReader().read_bundle(Path(path))
        source_result = self.read(Path(path))
        if not source_result.is_success or source_result.value is None:
            return OperationResult.stop(
                source_result.status,
                diagnostics=source_result.diagnostics,
                artifact_refs=source_result.artifact_refs,
            )
        return OperationResult.ok(ModelInputBundle(source_model=source_result.value))


ModelReaderImpl = FileModelReader
ScenarioModelReader = JsonModelReader
