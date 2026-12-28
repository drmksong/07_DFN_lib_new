"""Optional OCP/CadQuery excavation adapter."""

from __future__ import annotations

from dataclasses import dataclass, replace
import importlib.util
import math
import sys
from time import perf_counter
from typing import Iterable, Sequence

import numpy as np

from rockblocks.domain.blocks import (
    CandidateBlockSystem,
    BlockCandidate,
)
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.excavation import (
    BlockLineageEntry,
    ExcavationCandidateResult,
    ExcavationRequest,
)
from rockblocks.domain.geometry import (
    EllipseRegion,
    PolygonRegion,
)
from rockblocks.domain.ids import (
    SourceId,
)
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceSolid


@dataclass(frozen=True, slots=True)
class OcctAvailability:
    available: bool
    ocp_available: bool
    cadquery_available: bool
    message: str


@dataclass(frozen=True, slots=True)
class ExistingFaceSource:
    normal: np.ndarray
    centroid: np.ndarray
    source_ids: tuple[SourceId, ...]
    parent_object_refs: tuple[str, ...]


def occt_availability() -> OcctAvailability:
    ocp_available = importlib.util.find_spec("OCP") is not None
    cadquery_available = importlib.util.find_spec("cadquery") is not None
    available = ocp_available and cadquery_available
    if available:
        message = "OCP and CadQuery are available"
    elif not ocp_available and not cadquery_available:
        message = "OCP and CadQuery are not installed"
    elif not ocp_available:
        message = "OCP is not installed"
    else:
        message = "CadQuery is not installed"
    return OcctAvailability(
        available=available,
        ocp_available=ocp_available,
        cadquery_available=cadquery_available,
        message=message,
    )


def occt_available() -> bool:
    return occt_availability().available


def _failed(code: str, message: str) -> OperationResult:
    return OperationResult.stop(
        OperationStatus.FAILED,
        diagnostics=(
            Diagnostic(
                code=code,
                severity=Severity.ERROR,
                stage="geometry.backend.occt_carving",
                message=message,
            ),
        ),
    )


def _unsupported(message: str) -> OperationResult:
    return OperationResult.stop(
        OperationStatus.UNSUPPORTED,
        diagnostics=(
            Diagnostic(
                code="OCCT_UNAVAILABLE",
                severity=Severity.WARNING,
                stage="geometry.backend.occt_carving",
                message=message,
            ),
        ),
    )


def _load_cadquery():
    availability = occt_availability()
    if not availability.available:
        return None
    try:
        import cadquery as cq
        return cq
    except (ImportError, RuntimeError):
        return None


def _polygon_xyz(
    region: PolygonRegion,
    *,
    scale: float,
) -> tuple[np.ndarray, ...]:
    origin = np.asarray(region.frame.origin_xyz, dtype=np.float64) * scale
    basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
    outer_uv = np.asarray(region.outer_loop_uv, dtype=np.float64) * scale
    points: list[np.ndarray] = []
    for uv in outer_uv:
        point = (
            origin
            + float(uv[0]) * basis[:, 0]
            + float(uv[1]) * basis[:, 1]
        )
        if not np.all(np.isfinite(point)):
            raise ValueError("Source face contains a non-finite point")
        if not any(
            float(np.linalg.norm(point - existing)) <= 1e-12
            for existing in points
        ):
            points.append(np.asarray(point, dtype=np.float64))
    if len(points) < 3:
        raise ValueError("Source face requires at least three vertices")
    return tuple(points)


def _ellipse_polygon_xyz(
    region: EllipseRegion,
    *,
    scale: float,
) -> tuple[np.ndarray, ...]:
    origin = np.asarray(region.frame.origin_xyz, dtype=np.float64) * scale
    basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
    segments = 64
    angles = 2.0 * math.pi * np.arange(segments, dtype=np.float64) / segments
    major = float(region.semi_major_m) * scale
    minor = float(region.semi_minor_m) * scale
    return tuple(
        np.asarray(
            origin
            + major * math.cos(float(angle)) * basis[:, 0]
            + minor * math.sin(float(angle)) * basis[:, 1],
            dtype=np.float64,
        )
        for angle in angles
    )


def _surface_polygon_xyz(
    region: object,
    *,
    scale: float,
) -> tuple[np.ndarray, ...]:
    if isinstance(region, PolygonRegion):
        return _polygon_xyz(region, scale=scale)
    if isinstance(region, EllipseRegion):
        return _ellipse_polygon_xyz(region, scale=scale)
    raise ValueError(f"Unsupported surface region: {type(region).__name__}")


def _make_wire(cq, points: Sequence[np.ndarray]):
    return cq.Wire.makePolygon(
        [
            cq.Vector(float(point[0]), float(point[1]), float(point[2]))
            for point in points
        ],
        close=True,
    )


def _source_solid_to_cadquery(
    solid: SourceSolid,
    *,
    length_unit: str,
):
    cq = _load_cadquery()
    if cq is None:
        raise RuntimeError("CadQuery is unavailable")
    unit = str(length_unit).lower()
    scale = {"m": 1.0, "cm": 0.01, "mm": 0.001}.get(unit)
    if scale is None:
        raise ValueError(f"Unsupported length unit: {unit}")

    faces = []
    for boundary in solid.boundary_faces:
        region = boundary.region
        if not isinstance(region, PolygonRegion):
            raise ValueError("OCCT candidate conversion requires PolygonRegion boundary faces")
        outer_points = _polygon_xyz(region, scale=scale)
        outer_wire = _make_wire(cq, outer_points)
        inner_wires = []
        for hole_uv in getattr(region, "hole_loops_uv", ()):
            hole_region = PolygonRegion(
                frame=region.frame,
                outer_loop_uv=np.asarray(hole_uv, dtype=np.float64),
            )
            hole_points = _polygon_xyz(hole_region, scale=scale)
            inner_wires.append(_make_wire(cq, hole_points))
        faces.append(cq.Face.makeFromWires(outer_wire, inner_wires))
    if not faces:
        raise ValueError("SourceSolid has no boundary faces")
    shell = cq.Shell.makeShell(faces)
    solid_shape = cq.Solid.makeSolid(shell)
    if not solid_shape.isValid():
        raise ValueError("CadQuery could not build a valid solid")
    return solid_shape


def _loop_coordinates(
    face,
    edge_ids: Sequence,
    orientation: int,
    edge_by_id: dict,
    vertex_by_id: dict,
) -> tuple[np.ndarray, ...]:
    del face
    ordered = tuple(edge_ids)
    if orientation == -1:
        ordered = tuple(reversed(ordered))
    points: list[np.ndarray] = []
    for edge_id in ordered:
        edge = edge_by_id.get(int(edge_id))
        if edge is None:
            raise ValueError(f"Unknown edge {int(edge_id)}")
        vertex_id = (
            int(edge.start_vertex_id)
            if orientation == 1
            else int(edge.end_vertex_id)
        )
        point = vertex_by_id.get(vertex_id)
        if point is None:
            raise ValueError(f"Unknown vertex {vertex_id}")
        points.append(np.asarray(point, dtype=np.float64))
    deduplicated: list[np.ndarray] = []
    for point in points:
        if not any(
            float(np.linalg.norm(point - existing)) <= 1e-12
            for existing in deduplicated
        ):
            deduplicated.append(point)
    if len(deduplicated) >= 2 and np.linalg.norm(
        deduplicated[0] - deduplicated[-1]
    ) <= 1e-12:
        deduplicated.pop()
    return tuple(deduplicated)


def _shell_to_cadquery(
    candidate: CandidateBlockSystem,
    shell_id: object,
    *,
    length_unit: str = "m",
    shells_by_id: dict[int, object] | None = None,
    faces_by_id: dict[int, object] | None = None,
    edges_by_id: dict[int, object] | None = None,
    vertices_by_id: dict[int, np.ndarray] | None = None,
):
    cq = _load_cadquery()
    if cq is None:
        raise RuntimeError("CadQuery is unavailable")
    unit_scale = {"m": 1.0, "cm": 0.01, "mm": 0.001}.get(
        str(length_unit).lower()
    )
    if unit_scale is None:
        raise ValueError(f"Unsupported length unit: {length_unit}")

    if shells_by_id is None:
        shells_by_id = {int(item.shell_id): item for item in candidate.shells}
    shell = shells_by_id.get(int(shell_id))
    if shell is None:
        raise ValueError(f"Unknown shell {int(shell_id)}")

    edges = edges_by_id or {
        int(edge.edge_id): edge
        for edge in candidate.arrangement.network.edges
    }
    if vertices_by_id is None:
        vertices = {
            int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64) * unit_scale
            for vertex in candidate.arrangement.network.vertices.vertices
        }
    elif unit_scale == 1.0:
        vertices = vertices_by_id
    else:
        vertices = {
            vertex_id: np.asarray(point, dtype=np.float64) * unit_scale
            for vertex_id, point in vertices_by_id.items()
        }
    faces = faces_by_id or {
        int(face.face_id): face
        for face in candidate.arrangement.faces
    }
    cad_faces = []
    for face_use in shell.face_uses:
        face = faces.get(int(face_use.face_id))
        if face is None:
            raise ValueError(f"Unknown face {int(face_use.face_id)}")
        outer_points = _loop_coordinates(
            face,
            face.outer_loop.edge_ids,
            face_use.orientation,
            edges,
            vertices,
        )
        if len(outer_points) < 3:
            raise ValueError("Shell face has fewer than three vertices")
        outer_wire = _make_wire(cq, outer_points)
        inner_wires = []
        for inner_loop in face.inner_loops:
            inner_points = _loop_coordinates(
                face,
                inner_loop.edge_ids,
                face_use.orientation,
                edges,
                vertices,
            )
            if len(inner_points) >= 3:
                inner_wires.append(_make_wire(cq, inner_points))
        cad_faces.append(
            cq.Face.makeFromWires(outer_wire, inner_wires)
        )
    if not cad_faces:
        raise ValueError("Shell has no faces")
    cq_shell = cq.Shell.makeShell(cad_faces)
    cq_solid = cq.Solid.makeSolid(cq_shell)
    if not cq_solid.isValid():
        raise ValueError("CadQuery could not build a valid shell solid")
    return cq_solid


def candidate_block_to_cadquery(
    candidate: CandidateBlockSystem,
    block: BlockCandidate,
    *,
    length_unit: str = "m",
    shells_by_id: dict[int, object] | None = None,
    faces_by_id: dict[int, object] | None = None,
    edges_by_id: dict[int, object] | None = None,
    vertices_by_id: dict[int, np.ndarray] | None = None,
):
    outer = _shell_to_cadquery(
        candidate,
        block.outer_shell_id,
        length_unit=length_unit,
        shells_by_id=shells_by_id,
        faces_by_id=faces_by_id,
        edges_by_id=edges_by_id,
        vertices_by_id=vertices_by_id,
    )
    result = outer
    for cavity_id in block.cavity_shell_ids:
        cavity = _shell_to_cadquery(
            candidate,
            cavity_id,
            length_unit=length_unit,
            shells_by_id=shells_by_id,
            faces_by_id=faces_by_id,
            edges_by_id=edges_by_id,
            vertices_by_id=vertices_by_id,
        )
        result = result.cut(cavity)
    if not result.isValid():
        raise ValueError("Candidate block produced an invalid OCCT solid")
    return result


def source_solid_to_cadquery(
    solid: SourceSolid,
    *,
    length_unit: str = "m",
):
    return _source_solid_to_cadquery(
        solid,
        length_unit=length_unit,
    )


def _ocp_cut(cq_shape, cq_tool):
    availability = occt_availability()
    if not availability.available:
        raise RuntimeError("OCP/CadQuery is unavailable")
    try:
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
        operation = BRepAlgoAPI_Cut(cq_shape.wrapped, cq_tool.wrapped)
        operation.Build()
        if not operation.IsDone():
            raise RuntimeError("BRepAlgoAPI_Cut did not complete")
        shape = operation.Shape()
        import cadquery as cq
        return cq.Shape.cast(shape)
    except (ImportError, RuntimeError, TypeError) as exc:
        raise RuntimeError(f"OCP cut failed: {exc}") from exc


def _ocp_validate(shape) -> bool:
    availability = occt_availability()
    if not availability.available:
        return False
    try:
        from OCP.BRepCheck import BRepCheck_Analyzer
        return bool(BRepCheck_Analyzer(shape.wrapped).IsValid())
    except (ImportError, AttributeError, RuntimeError, TypeError):
        try:
            return bool(shape.isValid())
        except (AttributeError, RuntimeError, TypeError):
            return False


def _shape_solids(shape):
    try:
        solids = shape.Solids()
        return tuple(solid for solid in solids)
    except (AttributeError, RuntimeError, TypeError):
        return ()


def _newell_normal(points: Sequence[np.ndarray]) -> np.ndarray | None:
    if len(points) < 3:
        return None
    normal = np.zeros(3, dtype=np.float64)
    for index, point in enumerate(points):
        following = points[(index + 1) % len(points)]
        normal += np.cross(point, following)
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm <= 1e-15:
        return None
    return normal / normal_norm


def _deduplicate_xyz(
    points: Sequence[np.ndarray],
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    unique: list[np.ndarray] = []
    for point in points:
        candidate = np.asarray(point, dtype=np.float64)
        if not np.all(np.isfinite(candidate)):
            continue
        if not any(
            float(np.linalg.norm(candidate - existing)) <= tolerance
            for existing in unique
        ):
            unique.append(candidate.copy())
    if len(unique) >= 2 and float(np.linalg.norm(unique[0] - unique[-1])) <= tolerance:
        unique.pop()
    return tuple(unique)


def _wire_points(wire, tolerance: float) -> tuple[np.ndarray, ...]:
    points: list[np.ndarray] = []
    for vertex in wire.Vertices():
        point = np.asarray(vertex.toTuple(), dtype=np.float64)
        points.append(point)
    return _deduplicate_xyz(points, tolerance)


def _face_wire_points(
    ocp_wire,
    ocp_face,
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    import cadquery as cq
    from OCP.BRep import BRep_Tool
    from OCP.BRepTools import BRepTools_WireExplorer

    points: list[np.ndarray] = []
    explorer = BRepTools_WireExplorer(ocp_wire, ocp_face)
    while explorer.More():
        pnt = BRep_Tool.Pnt_s(explorer.CurrentVertex())
        points.append(
            np.asarray((pnt.X(), pnt.Y(), pnt.Z()), dtype=np.float64)
        )
        explorer.Next()
    if len(points) >= 3:
        return _deduplicate_xyz(points, tolerance)
    return _wire_points(cq.Wire.cast(ocp_wire), tolerance)


def _face_loop_points(
    candidate: CandidateBlockSystem,
    face_id: object,
    *,
    faces_by_id: dict[int, object] | None = None,
    edges_by_id: dict[int, object] | None = None,
    vertices_by_id: dict[int, np.ndarray] | None = None,
) -> tuple[np.ndarray, ...]:
    if faces_by_id is None:
        faces_by_id = {
            int(item.face_id): item
            for item in candidate.arrangement.faces
        }
    face = faces_by_id.get(int(face_id))
    if face is None:
        return ()
    vertices = vertices_by_id or {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in candidate.arrangement.network.vertices.vertices
    }
    edges = edges_by_id or {
        int(edge.edge_id): edge
        for edge in candidate.arrangement.network.edges
    }
    points: list[np.ndarray] = []
    for edge_id in face.outer_loop.edge_ids:
        edge = edges.get(int(edge_id))
        if edge is None:
            continue
        vertex = vertices.get(int(edge.start_vertex_id))
        if vertex is not None:
            points.append(vertex)
    return tuple(points)


def _precompute_existing_face_sources(
    candidate: CandidateBlockSystem,
    *,
    faces_by_id: dict[int, object] | None = None,
    edges_by_id: dict[int, object] | None = None,
    vertices_by_id: dict[int, np.ndarray] | None = None,
) -> tuple[ExistingFaceSource, ...]:
    if faces_by_id is None:
        faces_by_id = {
            int(face.face_id): face
            for face in candidate.arrangement.faces
        }
    if edges_by_id is None:
        edges_by_id = {
            int(edge.edge_id): edge
            for edge in candidate.arrangement.network.edges
        }
    if vertices_by_id is None:
        vertices_by_id = {
            int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
            for vertex in candidate.arrangement.network.vertices.vertices
        }

    descriptors: list[ExistingFaceSource] = []
    for face in candidate.arrangement.faces:
        existing_points = _face_loop_points(
            candidate,
            face.face_id,
            faces_by_id=faces_by_id,
            edges_by_id=edges_by_id,
            vertices_by_id=vertices_by_id,
        )
        if len(existing_points) < 3:
            continue
        existing_normal = _newell_normal(existing_points)
        if existing_normal is None:
            continue
        descriptors.append(
            ExistingFaceSource(
                normal=existing_normal,
                centroid=np.mean(np.vstack(existing_points), axis=0),
                source_ids=tuple(face.source.source_ids),
                parent_object_refs=tuple(face.source.parent_object_refs),
            )
        )
    return tuple(descriptors)


def _existing_face_source(
    candidate: CandidateBlockSystem,
    points: Sequence[np.ndarray],
    tolerance: float,
    existing_face_sources: Sequence[ExistingFaceSource] | None = None,
) -> tuple[tuple[SourceId, ...], tuple[str, ...]]:
    normal = _newell_normal(tuple(points))
    if normal is None:
        return (
            (SourceId("EXCAVATION_FREE_FACE"),),
            ("P4-02-excavation-free-face",),
        )
    centroid = np.mean(np.vstack(points), axis=0)
    if existing_face_sources is None:
        existing_face_sources = _precompute_existing_face_sources(candidate)
    for existing in existing_face_sources:
        dot = abs(float(np.dot(normal, existing.normal)))
        plane_residual = abs(
            float(np.dot(existing.normal, centroid - existing.centroid))
        )
        if dot >= 1.0 - tolerance and plane_residual <= 10.0 * tolerance:
            return (
                existing.source_ids,
                existing.parent_object_refs,
            )
    return (
        (SourceId("EXCAVATION_FREE_FACE"),),
        ("P4-02-excavation-free-face",),
    )


def _extract_occt_shell_faces(
    ocp_shape,
    original: CandidateBlockSystem,
    *,
    tolerance: float,
    existing_face_sources: Sequence[ExistingFaceSource] | None = None,
):
    from rockblocks.excavation.carving import ChunkFace

    try:
        import cadquery as cq
        from OCP.BRepTools import BRepTools
        from OCP.TopAbs import TopAbs_FACE
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS

        face_explorer = TopExp_Explorer(
            ocp_shape,
            TopAbs_FACE,
        )
        ocp_faces = []
        while face_explorer.More():
            ocp_face = TopoDS.Face(face_explorer.Current())
            ocp_faces.append(ocp_face)
            face_explorer.Next()
    except (ImportError, AttributeError, RuntimeError, TypeError) as exc:
        raise RuntimeError(
            f"Could not enumerate OCCT residual faces: {exc}"
        ) from exc

    chunks: list[ChunkFace] = []
    for ocp_face in ocp_faces:
        try:
            outer_ocp_wire = BRepTools.OuterWire_s(ocp_face)
            outer_points = _face_wire_points(
                outer_ocp_wire,
                ocp_face,
                tolerance,
            )
            if len(outer_points) < 3:
                continue
        except (AttributeError, RuntimeError, TypeError):
            continue

        outer_keys = {
            tuple(
                round(float(point[index]) / tolerance)
                for index in range(3)
            )
            for point in outer_points
        }
        inner_loops: list[tuple[np.ndarray, ...]] = []
        try:
            cad_face = cq.Face.cast(ocp_face)
            wires = cad_face.Wires()
        except (AttributeError, RuntimeError, TypeError):
            wires = ()
        for wire in wires:
            try:
                inner_points = _face_wire_points(
                    wire.wrapped,
                    ocp_face,
                    tolerance,
                )
            except (AttributeError, RuntimeError, TypeError):
                continue
            inner_keys = {
                tuple(
                    round(float(point[index]) / tolerance)
                    for index in range(3)
                )
                for point in inner_points
            }
            if inner_keys == outer_keys:
                continue
            if len(inner_points) >= 3:
                inner_loops.append(tuple(inner_points))

        source_ids, parent_refs = _existing_face_source(
            original,
            outer_points,
            tolerance,
            existing_face_sources=existing_face_sources,
        )
        chunks.append(
            ChunkFace(
                points=outer_points,
                source_ids=source_ids,
                parent_object_refs=parent_refs,
                inner_loops=tuple(inner_loops),
            )
        )
    return tuple(chunks)


def _chunk_bbox_volume(chunk) -> float:
    points = np.vstack([face.points for face in chunk.faces])
    spans = np.max(points, axis=0) - np.min(points, axis=0)
    return float(np.prod(np.maximum(spans, 0.0)))


def _extract_occt_residual_shells(
    residual_solid,
    original: CandidateBlockSystem,
    *,
    tolerance: float,
    existing_face_sources: Sequence[ExistingFaceSource] | None = None,
):
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from rockblocks.excavation.carving import PolyhedronChunk

    shell_explorer = TopExp_Explorer(residual_solid.wrapped, TopAbs_SHELL)
    shell_chunks: list[PolyhedronChunk] = []
    while shell_explorer.More():
        ocp_shell = TopoDS.Shell(shell_explorer.Current())
        faces = _extract_occt_shell_faces(
            ocp_shell,
            original,
            tolerance=tolerance,
            existing_face_sources=existing_face_sources,
        )
        if faces:
            shell_chunks.append(PolyhedronChunk(faces=faces))
        shell_explorer.Next()

    if not shell_chunks:
        faces = _extract_occt_shell_faces(
            residual_solid.wrapped,
            original,
            tolerance=tolerance,
            existing_face_sources=existing_face_sources,
        )
        if not faces:
            return None, ()
        return PolyhedronChunk(faces=faces), ()

    if len(shell_chunks) == 1:
        return shell_chunks[0], ()

    ranked = sorted(
        shell_chunks,
        key=_chunk_bbox_volume,
        reverse=True,
    )
    return ranked[0], tuple(ranked[1:])


@dataclass(frozen=True, slots=True)
class OcctCutVerification:
    original_block_count: int
    residual_solid_count: int
    removed_block_count: int
    split_block_count: int
    modified_block_count: int
    unchanged_block_count: int
    residual_volume_m3: float


def _shape_aabb(
    shape,
    *,
    margin: float = 1e-5,
) -> tuple[np.ndarray, np.ndarray]:
    bb = shape.BoundingBox()
    return (
        np.array((bb.xmin - margin, bb.ymin - margin, bb.zmin - margin), dtype=np.float64),
        np.array((bb.xmax + margin, bb.ymax + margin, bb.zmax + margin), dtype=np.float64),
    )


def _block_aabb(
    block: BlockCandidate,
    shells_by_id: dict[int, object],
    faces_by_id: dict[int, object],
    edges_by_id: dict[int, object],
    vertices_by_id: dict[int, np.ndarray],
) -> tuple[np.ndarray, np.ndarray] | None:
    shell = shells_by_id.get(int(block.outer_shell_id))
    if shell is None:
        return None
    pts: list[np.ndarray] = []
    for fu in shell.face_uses:
        face = faces_by_id.get(int(fu.face_id))
        if face is None:
            continue
        for eid in face.outer_loop.edge_ids:
            edge = edges_by_id.get(int(eid))
            if edge is None:
                continue
            pt = vertices_by_id.get(int(edge.start_vertex_id))
            if pt is not None:
                pts.append(pt)
    if not pts:
        return None
    arr = np.vstack(pts)
    return np.min(arr, axis=0), np.max(arr, axis=0)


def _aabbs_disjoint(
    a: tuple[np.ndarray, np.ndarray] | None,
    b: tuple[np.ndarray, np.ndarray] | None,
) -> bool:
    if a is None or b is None:
        return False
    return bool(np.any(a[1] < b[0]) or np.any(b[1] < a[0]))


def _block_to_chunks(
    candidate: CandidateBlockSystem,
    block: BlockCandidate,
    shells_by_id: dict[int, object],
    faces_by_id: dict[int, object],
    edges_by_id: dict[int, object],
    vertices_by_id: dict[int, np.ndarray],
):
    from rockblocks.excavation.carving import ChunkFace, PolyhedronChunk

    def _shell_to_chunk(shell_id: int) -> PolyhedronChunk | None:
        shell = shells_by_id.get(shell_id)
        if shell is None:
            return None
        chunk_faces: list[ChunkFace] = []
        for fu in shell.face_uses:
            face = faces_by_id.get(int(fu.face_id))
            if face is None:
                continue
            pts = tuple(
                vertices_by_id[int(edges_by_id[int(eid)].start_vertex_id)]
                for eid in face.outer_loop.edge_ids
                if int(eid) in edges_by_id
                and int(edges_by_id[int(eid)].start_vertex_id) in vertices_by_id
            )
            if len(pts) < 3:
                continue
            if fu.orientation < 0:
                pts = tuple(reversed(pts))
            inner_loops = []
            for inner in face.inner_loops:
                ipts = tuple(
                    vertices_by_id[int(edges_by_id[int(eid)].start_vertex_id)]
                    for eid in inner.edge_ids
                    if int(eid) in edges_by_id
                    and int(edges_by_id[int(eid)].start_vertex_id) in vertices_by_id
                )
                if len(ipts) >= 3:
                    inner_loops.append(
                        tuple(reversed(ipts)) if fu.orientation < 0 else ipts
                    )
            chunk_faces.append(
                ChunkFace(
                    points=pts,
                    source_ids=tuple(face.source.source_ids),
                    parent_object_refs=tuple(face.source.parent_object_refs),
                    inner_loops=tuple(inner_loops),
                )
            )
        return PolyhedronChunk(faces=tuple(chunk_faces)) if chunk_faces else None

    outer = _shell_to_chunk(int(block.outer_shell_id))
    cavs = tuple(
        c
        for cid in block.cavity_shell_ids
        if (c := _shell_to_chunk(int(cid))) is not None
    )
    return outer, cavs


def verify_occt_cut_components(
    candidate: CandidateBlockSystem,
    excavation: SourceSolid,
    *,
    length_unit: str = "m",
    tolerance: float = 1e-9,
) -> OperationResult[OcctCutVerification]:
    availability = occt_availability()
    if not availability.available:
        return _unsupported(availability.message)
    try:
        excavation_shape = _source_solid_to_cadquery(
            excavation,
            length_unit=length_unit,
        )
    except (RuntimeError, TypeError, ValueError) as exc:
        return _failed(
            "OCCT_EXCAVATION_CONVERSION_FAILED",
            f"Could not convert excavation solid to OCCT: {exc}",
        )

    removed = 0
    split = 0
    modified = 0
    unchanged = 0
    residual_count = 0
    residual_volume = 0.0
    try:
        exc_aabb = _shape_aabb(excavation_shape)
        shells_by_id = {int(s.shell_id): s for s in candidate.shells}
        faces_by_id = {int(f.face_id): f for f in candidate.arrangement.faces}
        vertices_by_id = {
            int(v.vertex_id): np.asarray(v.xyz, dtype=np.float64)
            for v in candidate.arrangement.network.vertices.vertices
        }
        edges_by_id = {
            int(e.edge_id): e for e in candidate.arrangement.network.edges
        }
        total_blocks = len(candidate.blocks)
        for block_idx, block in enumerate(candidate.blocks, start=1):
            if total_blocks >= 10 and (block_idx == 1 or block_idx % 25 == 0 or block_idx == total_blocks):
                print(
                    f"[occt] carving block {block_idx}/{total_blocks}",
                    file=sys.stderr,
                    flush=True,
                )
            if _aabbs_disjoint(
                _block_aabb(block, shells_by_id, faces_by_id, edges_by_id, vertices_by_id),
                exc_aabb,
            ):
                unchanged += 1
                residual_count += 1
                outer_chunk, _ = _block_to_chunks(
                    candidate, block, shells_by_id, faces_by_id, edges_by_id, vertices_by_id
                )
                if outer_chunk is not None:
                    from rockblocks.excavation.carving import _signed_volume_chunk

                    residual_volume += abs(float(_signed_volume_chunk(outer_chunk)))
                continue
            block_shape = candidate_block_to_cadquery(
                candidate,
                block,
                length_unit=length_unit,
                shells_by_id=shells_by_id,
                faces_by_id=faces_by_id,
                edges_by_id=edges_by_id,
                vertices_by_id=vertices_by_id,
            )
            cut_shape = _ocp_cut(block_shape, excavation_shape)
            if not _ocp_validate(cut_shape):
                return _failed(
                    "OCCT_CUT_INVALID",
                    f"OCCT cut result for block {int(block.block_id)} is invalid",
                )
            solids = _shape_solids(cut_shape)
            if len(solids) == 0:
                removed += 1
                continue
            residual_count += len(solids)
            volumes = [float(solid.Volume()) for solid in solids]
            residual_volume += sum(volumes)
            if len(solids) > 1:
                split += 1
            else:
                block_volume = float(block_shape.Volume())
                if abs(volumes[0] - block_volume) <= tolerance:
                    unchanged += 1
                else:
                    modified += 1
    except (RuntimeError, TypeError, ValueError) as exc:
        return _failed(
            "OCCT_CUT_FAILED",
            f"OCCT block cut failed: {exc}",
        )

    return OperationResult.ok(
        OcctCutVerification(
            original_block_count=len(candidate.blocks),
            residual_solid_count=residual_count,
            removed_block_count=removed,
            split_block_count=split,
            modified_block_count=modified,
            unchanged_block_count=unchanged,
            residual_volume_m3=residual_volume,
        )
    )


def carve_with_occt(
    validated,
    request: ExcavationRequest,
    *,
    tolerance: float,
    volume_tolerance: float,
):
    """Opt-in OCCT excavation that preserves the existing CandidateBlockSystem contract."""
    availability = occt_availability()
    if not availability.available:
        return _unsupported(availability.message)
    if validated is None or request is None:
        return _failed(
            "INVALID_CONFIGURATION",
            "validated and request inputs must not be None",
        )
    carve_started = perf_counter()
    try:
        from rockblocks.excavation.service import (
            align_excavation_solid_to_working,
        )

        excavation_solid = align_excavation_solid_to_working(
            request.excavation_solid,
            length_unit=request.length_unit,
            origin_shift_xyz=request.origin_shift_xyz,
        )
    except (TypeError, ValueError, RuntimeError) as exc:
        return _failed(
            "OCCT_CARVE_FAILED",
            f"OCCT excavation preparation failed: {exc}",
        )

    try:
        excavation_shape = _source_solid_to_cadquery(
            excavation_solid,
            length_unit="m",
        )
    except (RuntimeError, TypeError, ValueError) as exc:
        return _failed(
            "OCCT_EXCAVATION_CONVERSION_FAILED",
            f"Could not convert excavation solid to OCCT: {exc}",
        )

    try:
        candidate = validated.candidate_system

        from rockblocks.excavation.carving import (
            ChunkFace,
            PolyhedronChunk,
            _build_candidate_system,
        )

        outer_groups: list[tuple[PolyhedronChunk, ...]] = []
        cavities_by_group: list[tuple[PolyhedronChunk, ...]] = []
        lineage: list[BlockLineageEntry] = []
        next_block_id = 0

        exc_aabb = _shape_aabb(excavation_shape)
        shells_by_id = {int(s.shell_id): s for s in candidate.shells}
        faces_by_id = {int(f.face_id): f for f in candidate.arrangement.faces}
        vertices_by_id = {
            int(v.vertex_id): np.asarray(v.xyz, dtype=np.float64)
            for v in candidate.arrangement.network.vertices.vertices
        }
        edges_by_id = {
            int(e.edge_id): e for e in candidate.arrangement.network.edges
        }
        existing_face_sources = _precompute_existing_face_sources(
            candidate,
            faces_by_id=faces_by_id,
            edges_by_id=edges_by_id,
            vertices_by_id=vertices_by_id,
        )
        total_blocks = len(candidate.blocks)
        for block_idx, block in enumerate(candidate.blocks, start=1):
            if total_blocks >= 10 and (block_idx == 1 or block_idx % 25 == 0 or block_idx == total_blocks):
                print(
                    f"[occt] carving block {block_idx}/{total_blocks}",
                    file=sys.stderr,
                    flush=True,
                )
            if _aabbs_disjoint(
                _block_aabb(block, shells_by_id, faces_by_id, edges_by_id, vertices_by_id),
                exc_aabb,
            ):
                try:
                    outer_chunk, cavity_chunks = _block_to_chunks(
                        candidate, block, shells_by_id, faces_by_id, edges_by_id, vertices_by_id
                    )
                except (RuntimeError, TypeError, ValueError) as exc:
                    return _failed(
                        "OCCT_CUT_FAILED",
                        f"OCCT block cut failed: {exc}",
                    )
                if outer_chunk is not None:
                    outer_groups.append((outer_chunk,))
                    cavities_by_group.append(cavity_chunks)
                    child_id = type(block.block_id)(next_block_id)
                    next_block_id += 1
                    lineage.append(
                        BlockLineageEntry(
                            parent_block_ids=(block.block_id,),
                            child_block_ids=(child_id,),
                            change_type="unchanged",
                        )
                    )
                continue
            try:
                block_shape = candidate_block_to_cadquery(
                    candidate,
                    block,
                    length_unit="m",
                    shells_by_id=shells_by_id,
                    faces_by_id=faces_by_id,
                    edges_by_id=edges_by_id,
                    vertices_by_id=vertices_by_id,
                )
                cut_shape = _ocp_cut(block_shape, excavation_shape)
            except (RuntimeError, TypeError, ValueError) as exc:
                return _failed(
                    "OCCT_CUT_FAILED",
                    f"OCCT block cut failed: {exc}",
                )
            if not _ocp_validate(cut_shape):
                return _failed(
                    "OCCT_CUT_INVALID",
                    f"OCCT cut result for block {int(block.block_id)} is invalid",
                )
            try:
                residual_solids = _shape_solids(cut_shape)
                valid_residuals = []
                for residual_solid in residual_solids:
                    residual_volume = float(residual_solid.Volume())
                    if residual_volume > volume_tolerance:
                        valid_residuals.append(residual_solid)
            except (RuntimeError, TypeError, ValueError) as exc:
                return _failed(
                    "OCCT_CUT_FAILED",
                    f"OCCT block cut failed: {exc}",
                )

            if not valid_residuals:
                lineage.append(
                    BlockLineageEntry(
                        parent_block_ids=(block.block_id,),
                        child_block_ids=(),
                        change_type="removed",
                    )
                )
                continue

            block_start = next_block_id
            component_count = 0
            residual_volumes: list[float] = []
            for residual_solid in valid_residuals:
                outer_chunk, cavity_chunks = _extract_occt_residual_shells(
                    residual_solid,
                    candidate,
                    tolerance=tolerance,
                    existing_face_sources=existing_face_sources,
                )
                if outer_chunk is None:
                    continue
                outer_groups.append((outer_chunk,))
                cavities_by_group.append(cavity_chunks)
                component_count += 1
                try:
                    residual_volumes.append(float(residual_solid.Volume()))
                except (RuntimeError, TypeError, ValueError) as exc:
                    return _failed(
                        "OCCT_CUT_FAILED",
                        f"OCCT block cut failed: {exc}",
                    )

            if component_count == 0:
                lineage.append(
                    BlockLineageEntry(
                        parent_block_ids=(block.block_id,),
                        child_block_ids=(),
                        change_type="removed",
                    )
                )
                continue

            next_block_id += component_count
            child_ids = tuple(
                type(block.block_id)(index)
                for index in range(block_start, next_block_id)
            )
            try:
                original_volume = float(block_shape.Volume())
            except (RuntimeError, TypeError, ValueError) as exc:
                return _failed(
                    "OCCT_CUT_FAILED",
                    f"OCCT block cut failed: {exc}",
                )
            if component_count > 1:
                change_type = "split"
            elif abs(sum(residual_volumes) - original_volume) <= max(
                volume_tolerance,
                abs(original_volume) * volume_tolerance,
            ):
                change_type = "unchanged"
            else:
                change_type = "modified"
            lineage.append(
                BlockLineageEntry(
                    parent_block_ids=(block.block_id,),
                    child_block_ids=child_ids,
                    change_type=change_type,
                )
            )

        if not outer_groups:
            return _failed(
                "OCCT_CUT_REMOVED_ALL_BLOCKS",
                "OCCT cut removed every rock block",
            )

        candidate_result_system = _build_candidate_system(
            tuple(outer_groups),
            tuple(cavities_by_group),
            model_revision=candidate.model_revision,
            tolerance=tolerance,
            initial_surface_id=1000,
            cavities_already_inward=True,
            canonicalize_axis_aligned=False,
        )
        result = ExcavationCandidateResult(
            candidate_system=candidate_result_system,
            lineage=tuple(lineage),
            stage_durations_s=(
                ("carve_with_occt", perf_counter() - carve_started),
            ),
        )
        return OperationResult.ok(result)
    except (RuntimeError, TypeError, ValueError) as exc:
        return _failed(
            "OCCT_CUT_REVERSE_CONVERSION_FAILED",
            f"Could not reverse OCCT solid components to CandidateBlockSystem: {exc}",
        )


class OcctGeometryBackend:
    """Lazy OCP-backed selection wrapper around Python geometry operations."""

    def __init__(
        self,
        python_backend,
        *,
        occt_excavation: bool = True,
        tunnel_then_joints: bool = False,
    ) -> None:
        availability = occt_availability()
        if not availability.available:
            raise RuntimeError(availability.message)
        self._python_backend = python_backend
        self._name = "occt"
        self._version = "occt-optional"
        self._occt_excavation = bool(occt_excavation)
        self._tunnel_then_joints = bool(tunnel_then_joints)
        self._capabilities = replace(
            python_backend.capabilities,
            occt_excavation=self._occt_excavation,
            tunnel_then_joints=self._tunnel_then_joints,
        )

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    @property
    def capabilities(self):
        return self._capabilities

    def __getattr__(self, name: str):
        return getattr(self._python_backend, name)


def create_occt_geometry_backend(config):
    availability = occt_availability()
    if not availability.available:
        return _unsupported(availability.message)
    try:
        from rockblocks.geometry.backend.python_backend import PythonGeometryBackend

        python_backend = PythonGeometryBackend(
            config.tolerances,
            concave_polygons=config.requested_capabilities.concave_polygons,
            coplanar_overlaps=config.requested_capabilities.coplanar_overlaps,
            multi_surface_vertices=config.requested_capabilities.multi_surface_vertices,
            multi_surface_edges=config.requested_capabilities.multi_surface_edges,
            faces_with_holes=config.requested_capabilities.faces_with_holes,
            multiple_shells=config.requested_capabilities.multiple_shells,
            nonmanifold_contacts=config.requested_capabilities.nonmanifold_contacts,
            excavation=config.requested_capabilities.excavation,
            fracture_embedding=config.requested_capabilities.fracture_embedding,
        )
        return OperationResult.ok(
            OcctGeometryBackend(
                python_backend,
                occt_excavation=(
                    config.requested_capabilities.occt_excavation
                ),
                tunnel_then_joints=(
                    config.requested_capabilities.tunnel_then_joints
                ),
            )
        )
    except (RuntimeError, TypeError, ValueError) as exc:
        return _failed(
            "OCCT_BACKEND_CREATE_FAILED",
            f"Could not create OCCT geometry backend: {exc}",
        )
