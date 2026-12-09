"""P4-02 three-dimensional excavation carving helpers."""

from dataclasses import dataclass
import math

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    Shell,
)
from rockblocks.domain.excavation import BlockLineageEntry, ExcavationCandidateResult
from rockblocks.domain.enums import BoundaryRole
from rockblocks.domain.ids import (
    BlockId,
    EdgeId,
    FaceId,
    FaceUseId,
    ShellId,
    SourceId,
    SurfaceId,
    VertexId,
)
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.source import SourceSolid
from rockblocks.domain.topology import (
    DirectedEdge,
    EdgeLoop,
    EdgeNetwork,
    FaceArrangement,
    FacePatch,
    FaceUse,
    Vertex,
    VertexTable,
)
from rockblocks.geometry.spatial_index import BoundingBox, BoundingBoxIndex
from rockblocks.geometry._triangulation import (
    triangulate_polygon_2d,
    triangulate_polygon_with_holes_2d,
)


@dataclass(frozen=True, slots=True)
class ChunkFace:
    points: tuple[np.ndarray, ...]
    source_ids: tuple[SourceId, ...] = ()
    parent_object_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PolyhedronChunk:
    faces: tuple[ChunkFace, ...]


def _normal(points: tuple[np.ndarray, ...] | np.ndarray) -> np.ndarray:
    array = np.asarray(points, dtype=np.float64)
    if len(array) < 3:
        return np.zeros(3, dtype=np.float64)
    normal = np.sum(
        np.cross(array, np.roll(array, -1, axis=0)),
        axis=0,
    )
    length = float(np.linalg.norm(normal))
    if length <= 1e-15:
        return np.zeros(3, dtype=np.float64)
    return normal / length


def _chunk_points(chunk: PolyhedronChunk) -> np.ndarray:
    unique: dict[tuple[float, float, float], np.ndarray] = {}
    for face in chunk.faces:
        for point in face.points:
            key = tuple(float(value) for value in point)
            unique[key] = np.asarray(point, dtype=np.float64)
    return np.vstack(tuple(unique.values()))


def _chunk_centroid(chunk: PolyhedronChunk) -> np.ndarray:
    points = _chunk_points(chunk)
    return np.mean(points, axis=0)


def _signed_volume_chunk(chunk: PolyhedronChunk) -> float:
    points = _chunk_points(chunk)
    if len(points) == 0:
        return 0.0
    reference = points[0]
    volume = 0.0
    for face in chunk.faces:
        if len(face.points) < 3:
            continue
        for index in range(1, len(face.points) - 1):
            volume += float(
                np.dot(
                    reference,
                    np.cross(
                        np.asarray(face.points[index], dtype=np.float64),
                        np.asarray(face.points[index + 1], dtype=np.float64),
                    ),
                )
            ) / 6.0
    return abs(volume)


def _shell_points(
    system: CandidateBlockSystem,
    shell: Shell,
) -> np.ndarray:
    vertices = {
        vertex.vertex_id: np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in system.arrangement.network.vertices.vertices
    }
    edges = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }
    faces = {
        face.face_id: face
        for face in system.arrangement.faces
    }
    points: list[np.ndarray] = []
    for face_use in shell.face_uses:
        face = faces.get(face_use.face_id)
        if face is None:
            continue
        for edge_id in face.outer_loop.edge_ids:
            edge = edges.get(edge_id)
            if edge is None:
                continue
            points.append(vertices[edge.start_vertex_id])
            points.append(vertices[edge.end_vertex_id])
    if not points:
        return np.empty((0, 3), dtype=np.float64)
    stacked = np.vstack(points)
    unique: dict[tuple[float, float, float], np.ndarray] = {}
    for point in stacked:
        key = tuple(float(value) for value in point)
        unique[key] = point
    return np.vstack(tuple(unique.values()))


def _face_points_global(
    system: CandidateBlockSystem,
    face,
) -> tuple[np.ndarray, ...]:
    vertices = {
        vertex.vertex_id: np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in system.arrangement.network.vertices.vertices
    }
    edges = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }
    points: list[np.ndarray] = []
    for edge_id in face.outer_loop.edge_ids:
        edge = edges.get(edge_id)
        if edge is None:
            continue
        points.append(vertices[edge.start_vertex_id])
    return tuple(points)


def _shell_chunk(
    system: CandidateBlockSystem,
    shell: Shell,
) -> PolyhedronChunk:
    faces = {
        face.face_id: face
        for face in system.arrangement.faces
    }
    chunk_faces: list[ChunkFace] = []
    for face_use in shell.face_uses:
        face = faces.get(face_use.face_id)
        if face is None:
            continue
        points = _face_points_global(system, face)
        if len(points) >= 3:
            chunk_faces.append(
                ChunkFace(
                    points=points,
                    source_ids=tuple(face.source.source_ids),
                    parent_object_refs=tuple(face.source.parent_object_refs),
                )
            )
    return PolyhedronChunk(faces=tuple(chunk_faces))


def _solid_points(solid: SourceSolid) -> np.ndarray:
    points: list[np.ndarray] = []
    for face in solid.boundary_faces:
        region = face.region
        origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
        basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
        outer = np.asarray(region.outer_loop_uv, dtype=np.float64)
        points.append(outer @ basis[:, :2].T + origin)
    if not points:
        return np.empty((0, 3), dtype=np.float64)
    return np.vstack(points)


def _solid_chunk(solid: SourceSolid) -> PolyhedronChunk:
    faces: list[ChunkFace] = []
    for face in solid.boundary_faces:
        points = tuple(
            np.asarray(point, dtype=np.float64)
            for point in _region_global_points(face.region)
        )
        if len(points) >= 3:
            faces.append(
                ChunkFace(
                    points=points,
                    source_ids=(SourceId("EXCAVATION_FREE_FACE"),),
                    parent_object_refs=("P4-02-excavation-free-face",),
                )
            )
    return PolyhedronChunk(faces=tuple(faces))


def _clip_polyhedron_to_box(
    chunk: PolyhedronChunk,
    block_minimum: np.ndarray,
    block_maximum: np.ndarray,
    tolerance: float,
) -> PolyhedronChunk | None:
    residual: PolyhedronChunk | None = chunk
    planes = (
        (np.asarray((block_minimum[0], 0.0, 0.0), dtype=np.float64), np.asarray((-1.0, 0.0, 0.0), dtype=np.float64)),
        (np.asarray((block_maximum[0], 0.0, 0.0), dtype=np.float64), np.asarray((1.0, 0.0, 0.0), dtype=np.float64)),
        (np.asarray((0.0, block_minimum[1], 0.0), dtype=np.float64), np.asarray((0.0, -1.0, 0.0), dtype=np.float64)),
        (np.asarray((0.0, block_maximum[1], 0.0), dtype=np.float64), np.asarray((0.0, 1.0, 0.0), dtype=np.float64)),
        (np.asarray((0.0, 0.0, block_minimum[2]), dtype=np.float64), np.asarray((0.0, 0.0, -1.0), dtype=np.float64)),
        (np.asarray((0.0, 0.0, block_maximum[2]), dtype=np.float64), np.asarray((0.0, 0.0, 1.0), dtype=np.float64)),
    )
    for origin, normal in planes:
        if residual is None:
            return None
        inside, _outside = _clip_chunk(
            residual,
            origin,
            normal,
            tolerance,
        )
        residual = inside
    if residual is None:
        return None
    volume = abs(_signed_volume_chunk(residual))
    if volume <= tolerance:
        return None
    return residual


def _point_key(point: np.ndarray, tolerance: float) -> tuple:
    scale = 1.0 / max(tolerance, 1e-12)
    return tuple(int(round(float(value) * scale)) for value in point)


def _aabb(points: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    if len(points) == 0:
        return None
    finite = np.asarray(points, dtype=np.float64)
    if not np.all(np.isfinite(finite)):
        return None
    return np.min(finite, axis=0), np.max(finite, axis=0)


def _axis_aligned_box(points: np.ndarray, tolerance: float) -> tuple[np.ndarray, np.ndarray] | None:
    bounds = _aabb(points)
    if bounds is None:
        return None
    minimum, maximum = bounds
    unique: dict[tuple[int, int, int], np.ndarray] = {}
    for point in points:
        key = (
            int(round((float(point[0]) - float(minimum[0])) / max(tolerance, 1e-12))),
            int(round((float(point[1]) - float(minimum[1])) / max(tolerance, 1e-12))),
            int(round((float(point[2]) - float(minimum[2])) / max(tolerance, 1e-12))),
        )
        unique[key] = point
    if len(unique) != 8:
        return None
    return minimum, maximum


def _overlap_bounds(
    first_minimum: np.ndarray,
    first_maximum: np.ndarray,
    second_minimum: np.ndarray,
    second_maximum: np.ndarray,
    tolerance: float,
) -> tuple[np.ndarray, np.ndarray] | None:
    overlap_minimum = np.maximum(first_minimum, second_minimum)
    overlap_maximum = np.minimum(first_maximum, second_maximum)
    if np.any(overlap_maximum - overlap_minimum <= tolerance):
        return None
    return overlap_minimum, overlap_maximum


def _box_chunk(
    minimum: np.ndarray,
    maximum: np.ndarray,
    source_ids: tuple[SourceId, ...] = (),
    parent_object_refs: tuple[str, ...] = (),
    free_face: bool = False,
) -> PolyhedronChunk:
    x0, y0, z0 = minimum
    x1, y1, z1 = maximum
    vertices = (
        np.array((x0, y0, z0), dtype=np.float64),
        np.array((x1, y0, z0), dtype=np.float64),
        np.array((x1, y1, z0), dtype=np.float64),
        np.array((x0, y1, z0), dtype=np.float64),
        np.array((x0, y0, z1), dtype=np.float64),
        np.array((x1, y0, z1), dtype=np.float64),
        np.array((x1, y1, z1), dtype=np.float64),
        np.array((x0, y1, z1), dtype=np.float64),
    )
    face_indices = (
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    )
    faces: list[ChunkFace] = []
    for indices in face_indices:
        points = tuple(vertices[index] for index in indices)
        normal = _normal(points)
        if float(np.dot(normal, np.mean(points, axis=0) - (minimum + maximum) / 2.0)) < 0.0:
            points = tuple(reversed(points))
        faces.append(
            ChunkFace(
                points=points,
                source_ids=(
                    (SourceId("EXCAVATION_FREE_FACE"),)
                    if free_face
                    else source_ids
                ),
                parent_object_refs=(
                    tuple(parent_object_refs)
                    if free_face
                    else ()
                ),
            )
        )
    return PolyhedronChunk(faces=tuple(faces))


def _mark_free_box_faces(
    chunk: PolyhedronChunk,
    excavation_minimum: np.ndarray,
    excavation_maximum: np.ndarray,
    tolerance: float,
) -> PolyhedronChunk:
    marked: list[ChunkFace] = []
    for face in chunk.faces:
        cleaned = _clean_polygon(face.points, tolerance)
        if len(cleaned) < 3:
            continue
        centroid = np.mean(cleaned, axis=0)
        normal = _normal(cleaned)
        free = False
        for axis in range(3):
            if abs(float(normal[axis])) >= 1.0 - 1e-8:
                if (
                    abs(float(centroid[axis]) - float(excavation_minimum[axis])) <= tolerance
                    or abs(float(centroid[axis]) - float(excavation_maximum[axis])) <= tolerance
                ):
                    free = True
        marked.append(
            ChunkFace(
                points=face.points,
                source_ids=(
                    (SourceId("EXCAVATION_FREE_FACE"),)
                    if free
                    else face.source_ids
                ),
                parent_object_refs=(
                    ("P4-02-excavation-free-face",)
                    if free
                    else face.parent_object_refs
                ),
            )
        )
    return PolyhedronChunk(faces=tuple(marked))


def _copy_source(
    original_system: CandidateBlockSystem,
    original_shell: Shell,
    face_points: tuple[np.ndarray, ...],
    tolerance: float,
) -> ChunkFace:
    face_normal = _normal(face_points)
    face_centroid = np.mean(face_points, axis=0)
    faces = {
        face.face_id: face
        for face in original_system.arrangement.faces
    }
    original_face_ids = {
        int(face_use.face_id)
        for face_use in original_shell.face_uses
    }
    for face_id in sorted(original_face_ids):
        face = faces.get(FaceId(face_id))
        if face is None:
            continue
        original_points = _face_points_global(original_system, face)
        if len(original_points) < 3:
            continue
        original_normal = _normal(original_points)
        original_centroid = np.mean(original_points, axis=0)
        if abs(float(np.dot(original_normal, face_normal))) < 1.0 - 1e-8:
            continue
        plane_distance = abs(
            float(np.dot(original_points[0] - face_centroid, original_normal))
        )
        if plane_distance > tolerance:
            continue
        tangent_axes = (
            np.array((1.0, 0.0, 0.0), dtype=np.float64),
            np.array((0.0, 1.0, 0.0), dtype=np.float64),
            np.array((0.0, 0.0, 1.0), dtype=np.float64),
        )
        u = max(
            (
                axis - float(np.dot(axis, original_normal)) * original_normal
                for axis in tangent_axes
            ),
            key=lambda axis: float(np.linalg.norm(axis)),
        )
        u_norm = float(np.linalg.norm(u))
        if u_norm <= 1e-15:
            continue
        u /= u_norm
        v = np.cross(original_normal, u)
        v /= float(np.linalg.norm(v))
        origin = original_points[0]
        original_uv = np.asarray(
            [
                (
                    float(np.dot(point - origin, u)),
                    float(np.dot(point - origin, v)),
                )
                for point in original_points
            ],
            dtype=np.float64,
        )
        contained = True
        for point in face_points:
            uv = np.array(
                (
                    float(np.dot(point - origin, u)),
                    float(np.dot(point - origin, v)),
                ),
                dtype=np.float64,
            )
            inside = False
            boundary = False
            count = len(original_uv)
            for index in range(count):
                start = original_uv[index]
                end = original_uv[(index + 1) % count]
                segment = end - start
                length_sq = float(np.dot(segment, segment))
                if length_sq <= tolerance * tolerance:
                    continue
                parameter = min(
                    max(
                        float(np.dot(uv - start, segment)) / length_sq,
                        0.0,
                    ),
                    1.0,
                )
                closest = start + parameter * segment
                if float(np.linalg.norm(uv - closest)) <= tolerance:
                    boundary = True
                    break
                if (start[1] > uv[1]) != (end[1] > uv[1]):
                    x_intersect = start[0] + (
                        uv[1] - start[1]
                    ) * (end[0] - start[0]) / (end[1] - start[1])
                    if uv[0] < x_intersect:
                        inside = not inside
            if not boundary and not inside:
                contained = False
                break
        if contained:
            return ChunkFace(
                points=face_points,
                source_ids=tuple(face.source.source_ids),
                parent_object_refs=tuple(face.source.parent_object_refs),
            )
    return ChunkFace(
        points=face_points,
        source_ids=(SourceId("EXCAVATION_FREE_FACE"),),
        parent_object_refs=("P4-02-excavation-free-face",),
    )


def _preserve_chunk_sources(
    chunk: PolyhedronChunk,
    original: CandidateBlockSystem,
    original_shell: Shell,
    tolerance: float,
) -> PolyhedronChunk:
    preserved: list[ChunkFace] = []
    for face in chunk.faces:
        if (
            SourceId("EXCAVATION_FREE_FACE") in face.source_ids
            or face.source_ids
        ):
            if SourceId("EXCAVATION_FREE_FACE") in face.source_ids:
                preserved.append(face)
                continue
            preserved.append(face)
            continue
        cleaned = _clean_polygon(face.points, tolerance)
        if len(cleaned) < 3:
            continue
        copied = _copy_source(
            original,
            original_shell,
            cleaned,
            tolerance,
        )
        preserved.append(copied)
    return PolyhedronChunk(faces=tuple(preserved))


def _axis_aligned_corner_notch_chunk(
    block_minimum: np.ndarray,
    block_maximum: np.ndarray,
    excavation_minimum: np.ndarray,
    excavation_maximum: np.ndarray,
) -> PolyhedronChunk | None:
    x0, y0, z0 = (
        float(block_minimum[0]),
        float(block_minimum[1]),
        float(block_minimum[2]),
    )
    x1, y1, z1 = (
        float(block_maximum[0]),
        float(block_maximum[1]),
        float(block_maximum[2]),
    )
    ex0 = float(excavation_minimum[0])
    ey0 = float(excavation_minimum[1])
    ex1 = float(excavation_maximum[0])
    ey1 = float(excavation_maximum[1])
    ez0 = float(excavation_minimum[2])
    ez1 = float(excavation_maximum[2])

    if not (
        ex0 > x0
        and ex0 < x1
        and ex1 >= x1
        and ey0 > y0
        and ey0 < y1
        and ey1 >= y1
        and ez0 <= z0
        and ez1 >= z1
    ):
        return None

    xy_polygon = np.asarray(
        (
            (x0, y0),
            (x1, y0),
            (x1, ey0),
            (ex0, ey0),
            (ex0, y1),
            (x0, y1),
        ),
        dtype=np.float64,
    )
    bottom_triangles = triangulate_polygon_2d(xy_polygon)
    top_triangles = triangulate_polygon_2d(xy_polygon)
    if bottom_triangles is None or top_triangles is None:
        return None

    faces: list[ChunkFace] = []
    for a, b, c in bottom_triangles:
        faces.append(
            ChunkFace(
                points=(
                    np.array((float(a[0]), float(a[1]), z0), dtype=np.float64),
                    np.array((float(b[0]), float(b[1]), z0), dtype=np.float64),
                    np.array((float(c[0]), float(c[1]), z0), dtype=np.float64),
                )
            )
        )
    for a, b, c in top_triangles:
        faces.append(
            ChunkFace(
                points=(
                    np.array((float(a[0]), float(a[1]), z1), dtype=np.float64),
                    np.array((float(b[0]), float(b[1]), z1), dtype=np.float64),
                    np.array((float(c[0]), float(c[1]), z1), dtype=np.float64),
                )
            )
        )

    def quad(points: tuple[np.ndarray, ...], free: bool = False) -> None:
        faces.append(
            ChunkFace(
                points=points,
                source_ids=(SourceId("EXCAVATION_FREE_FACE"),)
                if free
                else (),
                parent_object_refs=("P4-02-excavation-free-face",)
                if free
                else (),
            )
        )

    quad(
        (
            np.array((x0, y0, z0)),
            np.array((x0, y1, z0)),
            np.array((x0, y1, z1)),
            np.array((x0, y0, z1)),
        )
    )
    quad(
        (
            np.array((x0, y0, z0)),
            np.array((x1, y0, z0)),
            np.array((x1, y0, z1)),
            np.array((x0, y0, z1)),
        )
    )
    quad(
        (
            np.array((ex0, ey0, z0)),
            np.array((ex0, y1, z0)),
            np.array((ex0, y1, z1)),
            np.array((ex0, ey0, z1)),
        ),
        free=True,
    )
    quad(
        (
            np.array((ex0, ey0, z0)),
            np.array((x1, ey0, z0)),
            np.array((x1, ey0, z1)),
            np.array((ex0, ey0, z1)),
        ),
        free=True,
    )
    quad(
        (
            np.array((x1, y0, z0)),
            np.array((x1, ey0, z0)),
            np.array((x1, ey0, z1)),
            np.array((x1, y0, z1)),
        )
    )
    quad(
        (
            np.array((x0, y1, z0)),
            np.array((ex0, y1, z0)),
            np.array((ex0, y1, z1)),
            np.array((x0, y1, z1)),
        )
    )
    return PolyhedronChunk(faces=tuple(faces))


def _box_difference(
    block_minimum: np.ndarray,
    block_maximum: np.ndarray,
    excavation_minimum: np.ndarray,
    excavation_maximum: np.ndarray,
    tolerance: float,
) -> tuple[str, tuple[PolyhedronChunk, ...], tuple[PolyhedronChunk, ...]]:
    overlap = _overlap_bounds(
        block_minimum,
        block_maximum,
        excavation_minimum,
        excavation_maximum,
        tolerance,
    )
    if overlap is None:
        return "unchanged", (), ()

    if (
        np.all(excavation_minimum <= block_minimum + tolerance)
        and np.all(excavation_maximum >= block_maximum - tolerance)
    ):
        return "removed", (), ()

    if (
        np.all(excavation_minimum > block_minimum + tolerance)
        and np.all(excavation_maximum < block_maximum - tolerance)
    ):
        cavity = _box_chunk(excavation_minimum, excavation_maximum, free_face=True)
        outer = _box_chunk(block_minimum, block_maximum)
        return "modified", (outer,), (cavity,)

    corner_notch = _axis_aligned_corner_notch_chunk(
        block_minimum,
        block_maximum,
        excavation_minimum,
        excavation_maximum,
    )
    if corner_notch is not None:
        cavity_minimum = np.array(
            (
                float(excavation_minimum[0]),
                float(excavation_minimum[1]),
                float(block_minimum[2]),
            ),
            dtype=np.float64,
        )
        cavity_maximum = np.array(
            (
                float(block_maximum[0]),
                float(block_maximum[1]),
                float(block_maximum[2]),
            ),
            dtype=np.float64,
        )
        cavity = _box_chunk(
            cavity_minimum,
            cavity_maximum,
            free_face=True,
        )
        outer = _box_chunk(block_minimum, block_maximum)
        return "modified", (outer,), (cavity,)

    x0, y0, z0 = block_minimum
    x1, y1, z1 = block_maximum
    ex0, ey0, ez0 = excavation_minimum
    ex1, ey1, ez1 = excavation_maximum

    residual_boxes: list[tuple[np.ndarray, np.ndarray]] = []

    # Slab cut: exact left/right split.
    for axis in range(3):
        begins_inside = float(excavation_minimum[axis]) > float(block_minimum[axis]) + tolerance
        ends_inside = float(excavation_maximum[axis]) < float(block_maximum[axis]) - tolerance
        spans_other_axes = all(
            (
                float(excavation_minimum[other]) <= float(block_minimum[other]) + tolerance
                and float(excavation_maximum[other]) >= float(block_maximum[other]) - tolerance
            )
            for other in range(3)
            if other != axis
        )
        if begins_inside and ends_inside and spans_other_axes:
            lower = block_minimum.copy()
            upper = block_maximum.copy()
            upper[axis] = excavation_minimum[axis]
            residual_boxes.append((lower, upper))
            lower = block_minimum.copy()
            lower[axis] = excavation_maximum[axis]
            upper = block_maximum.copy()
            residual_boxes.append((lower, upper))
            chunks = tuple(
                _mark_free_box_faces(
                    _box_chunk(minimum, maximum),
                    excavation_minimum,
                    excavation_maximum,
                    tolerance,
                )
                for minimum, maximum in residual_boxes
            )
            return "split", chunks, ()

    # General axis-aligned block difference: split the complement of the
    # excavation box into non-overlapping grid cells, then merge adjacent
    # residual cells into connected components.
    x_edges = sorted(set((float(x0), float(ex0), float(ex1), float(x1))))
    y_edges = sorted(set((float(y0), float(ey0), float(ey1), float(y1))))
    z_edges = sorted(set((float(z0), float(ez0), float(ez1), float(z1))))
    residual_cells: list[tuple[np.ndarray, np.ndarray]] = []
    for x_index in range(len(x_edges) - 1):
        for y_index in range(len(y_edges) - 1):
            for z_index in range(len(z_edges) - 1):
                minimum = np.array(
                    (
                        x_edges[x_index],
                        y_edges[y_index],
                        z_edges[z_index],
                    ),
                    dtype=np.float64,
                )
                maximum = np.array(
                    (
                        x_edges[x_index + 1],
                        y_edges[y_index + 1],
                        z_edges[z_index + 1],
                    ),
                    dtype=np.float64,
                )
                center = (minimum + maximum) / 2.0
                if (
                    np.all(center >= excavation_minimum - tolerance)
                    and np.all(center <= excavation_maximum + tolerance)
                ):
                    continue
                if np.prod(maximum - minimum) > tolerance:
                    residual_cells.append((minimum, maximum))

    if not residual_cells:
        return "removed", (), ()

    # Group residual grid cells into 6-connected components.
    remaining = list(range(len(residual_cells)))
    components: list[list[int]] = []
    while remaining:
        seed = remaining.pop()
        component = [seed]
        frontier = [seed]
        while frontier:
            current = frontier.pop()
            c_min, c_max = residual_cells[current]
            neighbors: list[int] = []
            for candidate in remaining:
                d_min, d_max = residual_cells[candidate]
                adjacent = False
                for axis in range(3):
                    shared = (
                        abs(float(c_max[axis]) - float(d_min[axis])) <= tolerance
                        or abs(float(d_max[axis]) - float(c_min[axis])) <= tolerance
                    )
                    overlap_other = all(
                        float(c_max[other]) > float(d_min[other]) + tolerance
                        and float(d_max[other]) > float(c_min[other]) + tolerance
                        for other in range(3)
                        if other != axis
                    )
                    if shared and overlap_other:
                        adjacent = True
                        break
                if adjacent:
                    neighbors.append(candidate)
            for candidate in neighbors:
                remaining.remove(candidate)
                component.append(candidate)
                frontier.append(candidate)
        components.append(component)

    chunks: list[PolyhedronChunk] = []
    for component in components:
        component_chunks = [
            _box_chunk(residual_cells[index][0], residual_cells[index][1])
            for index in component
        ]
        component_faces = [
            face
            for chunk in component_chunks
            for face in chunk.faces
        ]
        merged = PolyhedronChunk(faces=tuple(component_faces))
        chunks.append(
            _mark_free_box_faces(
                merged,
                excavation_minimum,
                excavation_maximum,
                tolerance,
            )
        )

    if len(chunks) == 1:
        return "modified", tuple(chunks), ()
    return "split", tuple(chunks), ()


def _line_segment_intersection(
    start: np.ndarray,
    end: np.ndarray,
    origin: np.ndarray,
    normal: np.ndarray,
) -> np.ndarray:
    direction = end - start
    denominator = float(np.dot(direction, normal))
    if abs(denominator) <= 1e-15:
        return start.copy()
    parameter = float(np.dot(origin - start, normal)) / denominator
    parameter = min(max(parameter, 0.0), 1.0)
    return start + parameter * direction


def _clean_polygon(
    points: tuple[np.ndarray, ...] | list[np.ndarray],
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    cleaned: list[np.ndarray] = []
    for point in points:
        array = np.asarray(point, dtype=np.float64)
        if not cleaned:
            cleaned.append(array)
        elif float(np.linalg.norm(array - cleaned[-1])) > tolerance:
            cleaned.append(array)
    if len(cleaned) > 1 and float(np.linalg.norm(cleaned[0] - cleaned[-1])) <= tolerance:
        cleaned.pop()
    if len(cleaned) < 3:
        return ()
    return tuple(cleaned)


def _clip_polygon(
    points: tuple[np.ndarray, ...],
    origin: np.ndarray,
    normal: np.ndarray,
    keep_inside: bool,
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    if len(points) == 0:
        return ()
    distances = [
        float(np.dot(point - origin, normal))
        for point in points
    ]
    output: list[np.ndarray] = []
    for index, point in enumerate(points):
        next_index = (index + 1) % len(points)
        next_point = points[next_index]
        distance = distances[index]
        next_distance = distances[next_index]
        inside = distance <= tolerance
        next_inside = next_distance <= tolerance
        if keep_inside:
            if inside:
                output.append(point)
            if inside != next_inside:
                output.append(
                    _line_segment_intersection(
                        point,
                        next_point,
                        origin,
                        normal,
                    )
                )
        else:
            outside = distance >= -tolerance
            next_outside = next_distance >= -tolerance
            if outside:
                output.append(point)
            if outside != next_outside:
                output.append(
                    _line_segment_intersection(
                        point,
                        next_point,
                        origin,
                        normal,
                    )
                )
    return _clean_polygon(output, tolerance)


def _plane_polygon(
    intersections: list[np.ndarray],
    origin: np.ndarray,
    normal: np.ndarray,
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    unique: list[np.ndarray] = []
    for point in intersections:
        if not any(
            float(np.linalg.norm(point - existing)) <= tolerance
            for existing in unique
        ):
            unique.append(point)
    if len(unique) < 3:
        return ()
    center = np.mean(unique, axis=0)
    tangent = np.array(
        [1.0, 0.0, 0.0],
        dtype=np.float64,
    )
    if abs(float(np.dot(tangent, normal))) > 0.9:
        tangent = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    tangent -= float(np.dot(tangent, normal)) * normal
    tangent /= np.linalg.norm(tangent)
    bitangent = np.cross(normal, tangent)
    bitangent /= np.linalg.norm(bitangent)
    unique.sort(
        key=lambda point: (
            math.atan2(
                float(np.dot(point - center, bitangent)),
                float(np.dot(point - center, tangent)),
            )
        )
    )
    polygon = _clean_polygon(unique, tolerance)
    if polygon:
        normal_polygon = _normal(polygon)
        if float(np.dot(normal_polygon, normal)) < 0.0:
            polygon = tuple(reversed(polygon))
    return polygon


def _clip_chunk(
    chunk: PolyhedronChunk,
    origin: np.ndarray,
    normal: np.ndarray,
    tolerance: float,
) -> tuple[PolyhedronChunk | None, PolyhedronChunk | None]:
    inside_faces: list[ChunkFace] = []
    outside_faces: list[ChunkFace] = []
    inside_intersections: list[np.ndarray] = []
    outside_intersections: list[np.ndarray] = []

    for face in chunk.faces:
        inside_polygon = _clip_polygon(
            face.points,
            origin,
            normal,
            keep_inside=True,
            tolerance=tolerance,
        )
        outside_polygon = _clip_polygon(
            face.points,
            origin,
            normal,
            keep_inside=False,
            tolerance=tolerance,
        )
        if len(inside_polygon) >= 3:
            inside_faces.append(
                ChunkFace(
                    points=inside_polygon,
                    source_ids=face.source_ids,
                    parent_object_refs=face.parent_object_refs,
                )
            )
        if len(outside_polygon) >= 3:
            outside_faces.append(
                ChunkFace(
                    points=outside_polygon,
                    source_ids=face.source_ids,
                    parent_object_refs=face.parent_object_refs,
                )
            )

        distances = [
            float(np.dot(point - origin, normal))
            for point in face.points
        ]
        for index, point in enumerate(face.points):
            next_point = face.points[(index + 1) % len(face.points)]
            next_distance = distances[(index + 1) % len(distances)]
            distance = distances[index]
            if (distance <= tolerance) != (next_distance <= tolerance):
                intersection = _line_segment_intersection(
                    point,
                    next_point,
                    origin,
                    normal,
                )
                inside_intersections.append(intersection)
                outside_intersections.append(intersection)

    inside_cap = _plane_polygon(
        inside_intersections,
        origin,
        normal,
        tolerance,
    )
    outside_cap = _plane_polygon(
        outside_intersections,
        origin,
        normal,
        tolerance,
    )
    if len(inside_cap) >= 3:
        inside_faces.append(
            ChunkFace(
                points=inside_cap,
                source_ids=(SourceId("EXCAVATION_FREE_FACE"),),
                parent_object_refs=("P4-02-excavation-free-face",),
            )
        )
    if len(outside_cap) >= 3:
        outside_faces.append(
            ChunkFace(
                points=outside_cap,
                source_ids=(SourceId("EXCAVATION_FREE_FACE"),),
                parent_object_refs=("P4-02-excavation-free-face",),
            )
        )

    inside = (
        PolyhedronChunk(faces=tuple(inside_faces))
        if inside_faces
        and abs(_signed_volume_chunk(PolyhedronChunk(faces=tuple(inside_faces))))
        > tolerance
        else None
    )
    outside = (
        PolyhedronChunk(faces=tuple(outside_faces))
        if outside_faces
        and abs(_signed_volume_chunk(PolyhedronChunk(faces=tuple(outside_faces))))
        > tolerance
        else None
    )
    return inside, outside


def _solid_planes(solid: SourceSolid) -> tuple[tuple[np.ndarray, np.ndarray], ...]:
    points = _solid_points(solid)
    bounds = _aabb(points)
    if bounds is None:
        return ()
    centroid = (bounds[0] + bounds[1]) / 2.0
    planes: list[tuple[np.ndarray, np.ndarray]] = []
    for face in solid.boundary_faces:
        region = face.region
        origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
        basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
        outer = np.asarray(region.outer_loop_uv, dtype=np.float64)
        face_points = outer @ basis[:, :2].T + origin
        normal = _normal(tuple(np.asarray(point) for point in face_points))
        if float(np.dot(normal, np.mean(face_points, axis=0) - centroid)) < 0.0:
            normal = -normal
        plane_origin = np.mean(face_points, axis=0)
        planes.append((plane_origin, normal))
    return tuple(planes)


def _point_in_convex_solid(
    point: np.ndarray,
    solid: SourceSolid,
    tolerance: float,
) -> bool:
    for origin, normal in _solid_planes(solid):
        if float(np.dot(point - origin, normal)) > tolerance:
            return False
    return True


def _region_global_points(region) -> np.ndarray:
    origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
    basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
    outer = np.asarray(region.outer_loop_uv, dtype=np.float64)
    return outer @ basis[:, :2].T + origin


def _profile_hole_for_y_axis(
    excavation: SourceSolid,
    y_minimum: float,
    y_maximum: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    side_points: list[np.ndarray] = []
    for face in excavation.boundary_faces:
        if str(face.source_id).startswith("TUNNEL_SIDE_"):
            points = _region_global_points(face.region)
            if len(points) >= 4:
                minimum_y = float(np.min(points[:, 1]))
                maximum_y = float(np.max(points[:, 1]))
                if maximum_y - minimum_y > 1e-12:
                    lower = np.asarray(
                        [
                            np.array((point[0], minimum_y, point[2]), dtype=np.float64)
                            if abs(float(point[1]) - minimum_y) <= 1e-12
                            else point
                            for point in points
                        ],
                        dtype=np.float64,
                    )
                    for point in lower:
                        if abs(float(point[1]) - minimum_y) <= 1e-12:
                            side_points.append(np.array((point[0], point[2]), dtype=np.float64))
                for point in points:
                    if abs(float(point[1]) - minimum_y) <= 1e-12:
                        side_points.append(np.array((point[0], point[2]), dtype=np.float64))

    unique: dict[tuple[float, float], np.ndarray] = {}
    for point in side_points:
        key = (round(float(point[0]), 12), round(float(point[1]), 12))
        unique[key] = point
    if len(unique) < 3:
        return None
    hole = np.vstack(tuple(unique.values()))
    center = np.mean(hole, axis=0)
    hole = hole[
        sorted(
            range(len(hole)),
            key=lambda index: math.atan2(
                float(hole[index][1] - center[1]),
                float(hole[index][0] - center[0]),
            ),
        )
    ]
    hole.setflags(write=False)
    return center, hole, np.array((y_minimum, y_maximum), dtype=np.float64)


def _through_tunnel_y_residual(
    block_chunk: PolyhedronChunk,
    block_minimum: np.ndarray,
    block_maximum: np.ndarray,
    excavation: SourceSolid,
    original_system: CandidateBlockSystem,
    original_shell: Shell,
    tolerance: float,
) -> PolyhedronChunk | None:
    hole_result = _profile_hole_for_y_axis(
        excavation,
        float(block_minimum[1]),
        float(block_maximum[1]),
    )
    if hole_result is None:
        return None
    _hole_center, hole_xz, y_range = hole_result
    outer_xz = np.asarray(
        (
            (float(block_minimum[0]), float(block_minimum[2])),
            (float(block_maximum[0]), float(block_minimum[2])),
            (float(block_maximum[0]), float(block_maximum[2])),
            (float(block_minimum[0]), float(block_maximum[2])),
        ),
        dtype=np.float64,
    )
    faces: list[ChunkFace] = []

    for y_value in (float(y_range[0]), float(y_range[1])):
        triangles = triangulate_polygon_with_holes_2d(
            outer_xz,
            (hole_xz,),
            area_tol=tolerance,
        )
        if triangles is None:
            return None
        for a, b, c in triangles:
            points = (
                np.array((float(a[0]), y_value, float(a[1])), dtype=np.float64),
                np.array((float(b[0]), y_value, float(b[1])), dtype=np.float64),
                np.array((float(c[0]), y_value, float(c[1])), dtype=np.float64),
            )
            copied = _copy_source(
                original_system,
                original_shell,
                points,
                tolerance,
            )
            faces.append(copied)

    # Preserve original exterior side faces on x and z planes.
    for face in block_chunk.faces:
        points = face.points
        if len(points) < 3:
            continue
        normal = _normal(points)
        centroid = np.mean(points, axis=0)
        if (
            abs(float(normal[1])) >= 1.0 - 1e-8
            and (
                abs(float(centroid[1]) - float(block_minimum[1])) <= tolerance
                or abs(float(centroid[1]) - float(block_maximum[1])) <= tolerance
            )
        ):
            continue
        faces.append(face)

    # Add clipped tunnel side faces as new excavation free faces.
    for face in excavation.boundary_faces:
        if not str(face.source_id).startswith("TUNNEL_SIDE_"):
            continue
        points = _region_global_points(face.region)
        clipped: list[np.ndarray] = []
        for point in points:
            clipped_point = point.copy()
            clipped_point[1] = min(
                max(float(clipped_point[1]), float(block_minimum[1]),
                    ),
                float(block_maximum[1]),
            )
            if not clipped or float(np.linalg.norm(clipped[-1] - clipped_point)) > tolerance:
                clipped.append(clipped_point)
        cleaned = _clean_polygon(clipped, tolerance)
        if len(cleaned) >= 3:
            faces.append(
                ChunkFace(
                    points=cleaned,
                    source_ids=(SourceId("EXCAVATION_FREE_FACE"),),
                    parent_object_refs=("P4-02-excavation-free-face",),
                )
            )
    return PolyhedronChunk(faces=tuple(faces))


def _convex_difference(
    block_chunk: PolyhedronChunk,
    excavation: SourceSolid,
    original_system: CandidateBlockSystem,
    original_shell: Shell,
    tolerance: float,
) -> tuple[str, tuple[PolyhedronChunk, ...]]:
    block_points = _chunk_points(block_chunk)
    excavation_points = _solid_points(excavation)
    if len(block_points) == 0 or len(excavation_points) == 0:
        return "unchanged", (block_chunk,)

    block_bounds = _aabb(block_points)
    excavation_bounds = _aabb(excavation_points)
    if block_bounds is None or excavation_bounds is None:
        return "unchanged", (block_chunk,)
    overlap = _overlap_bounds(
        block_bounds[0],
        block_bounds[1],
        excavation_bounds[0],
        excavation_bounds[1],
        tolerance,
    )
    if overlap is None:
        return "unchanged", (block_chunk,)

    through = _through_tunnel_y_residual(
        block_chunk,
        block_bounds[0],
        block_bounds[1],
        excavation,
        original_system,
        original_shell,
        tolerance,
    )
    if through is not None:
        return "modified", (through,)

    inside_all = all(
        _point_in_convex_solid(point, excavation, tolerance)
        for point in block_points
    )
    if inside_all:
        return "removed", ()

    outside_all = all(
        not _point_in_convex_solid(point, excavation, tolerance)
        for point in block_points
    )
    excavation_vertex_inside = any(
        np.all(point >= block_bounds[0] - tolerance)
        and np.all(point <= block_bounds[1] + tolerance)
        for point in excavation_points
    )
    if outside_all and not excavation_vertex_inside:
        return "unchanged", (block_chunk,)

    residual: list[PolyhedronChunk] = [block_chunk]
    kept: list[PolyhedronChunk] = []
    for origin, normal in _solid_planes(excavation):
        next_residual: list[PolyhedronChunk] = []
        for chunk in residual:
            inside, outside = _clip_chunk(chunk, origin, normal, tolerance)
            if outside is not None:
                kept.append(outside)
            if inside is not None:
                next_residual.append(inside)
        residual = next_residual
    if kept:
        return "split" if len(kept) > 1 else "modified", tuple(kept)
    if residual:
        return "modified", tuple(residual)
    return "removed", ()


def _point_dictionary(
    chunks: tuple[PolyhedronChunk, ...],
    cavities: tuple[PolyhedronChunk, ...],
    tolerance: float,
) -> dict[tuple, np.ndarray]:
    points: dict[tuple, np.ndarray] = {}
    for chunk in chunks + cavities:
        for face in chunk.faces:
            for point in face.points:
                points.setdefault(_point_key(point, tolerance), np.asarray(point, dtype=np.float64))
    return points


def _build_candidate_system(
    outer_groups: tuple[tuple[PolyhedronChunk, ...], ...],
    cavities_by_group: tuple[tuple[PolyhedronChunk, ...], ...],
    *,
    model_revision: str,
    tolerance: float,
) -> CandidateBlockSystem:
    all_chunks = tuple(
        chunk
        for group in outer_groups
        for chunk in group
    ) + tuple(
        cavity
        for cavities in cavities_by_group
        for cavity in cavities
    )
    point_map = _point_dictionary(all_chunks, (), tolerance)
    point_keys = sorted(point_map)
    vertex_id_by_key = {
        key: VertexId(index)
        for index, key in enumerate(point_keys)
    }
    vertex_by_id = {
        vertex_id_by_key[key]: np.asarray(point_map[key], dtype=np.float64)
        for key in point_keys
    }

    edge_pair_to_ids: dict[tuple[tuple, tuple], tuple[EdgeId, EdgeId]] = {}
    directed_edges: list[DirectedEdge] = []
    faces: list[FacePatch] = []
    source_surface_counter = 1000
    incident_surface_ids: dict[VertexId, set[SurfaceId]] = {
        vertex_id: set()
        for vertex_id in vertex_by_id
    }

    def append_chunk(
        chunk: PolyhedronChunk,
        *,
        orient_outward_for_cavity: bool = False,
    ) -> tuple[Shell, list[FaceId]]:
        nonlocal source_surface_counter
        chunk_centroid = _chunk_centroid(chunk)
        shell_face_ids: list[FaceId] = []
        shell_face_uses: list[FaceUse] = []

        for face in chunk.faces:
            cleaned = _clean_polygon(
                face.points,
                tolerance,
            )
            if len(cleaned) < 3:
                continue
            if orient_outward_for_cavity:
                face_normal = _normal(cleaned)
                face_centroid = np.mean(cleaned, axis=0)
                if float(np.dot(face_normal, face_centroid - chunk_centroid)) < 0.0:
                    cleaned = tuple(reversed(cleaned))

            vertex_ids: list[VertexId] = []
            support_surface_ids: list[SurfaceId] = []
            support_surface = SurfaceId(source_surface_counter)
            source_surface_counter += 1
            for point in cleaned:
                key = _point_key(point, tolerance)
                vertex_id = vertex_id_by_key[key]
                vertex_ids.append(vertex_id)
                incident_surface_ids[vertex_id].add(support_surface)

            loop_edge_ids: list[EdgeId] = []
            for index, start_vertex_id in enumerate(vertex_ids):
                end_vertex_id = vertex_ids[(index + 1) % len(vertex_ids)]
                start_key = _point_key(vertex_by_id[start_vertex_id], tolerance)
                end_key = _point_key(vertex_by_id[end_vertex_id], tolerance)
                pair = (
                    min(start_key, end_key),
                    max(start_key, end_key),
                )
                edge_ids = edge_pair_to_ids.get(pair)
                if edge_ids is None:
                    forward_id = EdgeId(2 * len(directed_edges) // 2)
                    reverse_id = EdgeId(forward_id + 1)
                    forward = DirectedEdge(
                        edge_id=forward_id,
                        start_vertex_id=start_vertex_id,
                        end_vertex_id=end_vertex_id,
                        reverse_edge_id=reverse_id,
                        incident_surface_ids=(support_surface,),
                    )
                    reverse = DirectedEdge(
                        edge_id=reverse_id,
                        start_vertex_id=end_vertex_id,
                        end_vertex_id=start_vertex_id,
                        reverse_edge_id=forward_id,
                        incident_surface_ids=(support_surface,),
                    )
                    directed_edges.extend((forward, reverse))
                    edge_ids = (forward_id, reverse_id)
                    edge_pair_to_ids[pair] = edge_ids

                forward_id, reverse_id = edge_ids
                forward_edge = next(
                    edge
                    for edge in directed_edges
                    if edge.edge_id == forward_id
                )
                if (
                    int(forward_edge.start_vertex_id) == int(start_vertex_id)
                    and int(forward_edge.end_vertex_id) == int(end_vertex_id)
                ):
                    loop_edge_ids.append(forward_id)
                else:
                    loop_edge_ids.append(reverse_id)

            face_id = FaceId(len(faces))
            source_ids = tuple(face.source_ids)
            source = SourceReference(
                source_ids=source_ids,
                parent_object_refs=tuple(face.parent_object_refs),
            )
            faces.append(
                FacePatch(
                    face_id=face_id,
                    support_surface_ids=(support_surface,),
                    outer_loop=EdgeLoop(edge_ids=tuple(loop_edge_ids)),
                    inner_loops=(),
                    source=source,
                )
            )
            shell_face_ids.append(face_id)
            shell_face_uses.append(
                FaceUse(
                    face_use_id=FaceUseId(len(shell_face_uses)),
                    face_id=face_id,
                    orientation=1,
                )
            )
        if not shell_face_ids:
            return Shell(ShellId(-1), ())
        return Shell(shell_id=ShellId(-1), face_uses=tuple(shell_face_uses)), shell_face_ids

    shells: list[Shell] = []
    outer_shell_ids: list[ShellId] = []
    cavity_shell_ids_by_group: list[tuple[ShellId, ...]] = []
    for group_index, group in enumerate(outer_groups):
        merged_chunk = PolyhedronChunk(
            faces=tuple(
                face
                for chunk in group
                for face in chunk.faces
            )
        )
        shell, _ = append_chunk(merged_chunk)
        shell_id = ShellId(len(shells))
        shells.append(
            Shell(
                shell_id=shell_id,
                face_uses=tuple(
                    FaceUse(
                        face_use_id=face_use.face_use_id,
                        face_id=face_use.face_id,
                        orientation=face_use.orientation,
                    )
                    for face_use in shell.face_uses
                ),
            )
        )
        group_cavity_shell_ids: list[ShellId] = []
        cavities = (
            cavities_by_group[group_index]
            if group_index < len(cavities_by_group)
            else ()
        )
        for cavity in cavities:
            cavity_shell, _ = append_chunk(
                cavity,
                orient_outward_for_cavity=True,
            )
            cavity_shell_id = ShellId(len(shells))
            shells.append(
                Shell(
                    shell_id=cavity_shell_id,
                    face_uses=tuple(
                        FaceUse(
                            face_use_id=face_use.face_use_id,
                            face_id=face_use.face_id,
                            orientation=-face_use.orientation,
                        )
                        for face_use in cavity_shell.face_uses
                    ),
                )
            )
            group_cavity_shell_ids.append(cavity_shell_id)
        outer_shell_ids.append(shell_id)
        cavity_shell_ids_by_group.append(tuple(group_cavity_shell_ids))

    vertices = tuple(
        Vertex(
            vertex_id=vertex_id,
            xyz=vertex_by_id[vertex_id],
            incident_surface_ids=tuple(sorted(incident_surface_ids[vertex_id])),
            incident_trace_ids=(),
        )
        for vertex_id in sorted(vertex_by_id)
    )
    vertex_table = VertexTable(vertices=vertices, model_revision=model_revision)
    edge_network = EdgeNetwork(
        vertices=vertex_table,
        edges=tuple(directed_edges),
        trace_edge_ids={},
        model_revision=model_revision,
    )
    arrangement = FaceArrangement(
        network=edge_network,
        faces=tuple(faces),
        model_revision=model_revision,
    )

    blocks: list[BlockCandidate] = []
    for chunk_index, outer_shell_id in enumerate(outer_shell_ids):
        cavity_ids = cavity_shell_ids_by_group[chunk_index]
        blocks.append(
            BlockCandidate(
                block_id=BlockId(chunk_index),
                outer_shell_id=outer_shell_id,
                cavity_shell_ids=cavity_ids,
            )
        )
    return CandidateBlockSystem(
        arrangement=arrangement,
        shells=tuple(shells),
        blocks=tuple(blocks),
        model_revision=model_revision,
    )


def carve_candidate_system(
    original: CandidateBlockSystem,
    excavation: SourceSolid,
    *,
    stage_id: str,
    tolerance: float,
    volume_tolerance: float,
) -> ExcavationCandidateResult:
    excavation_points = _solid_points(excavation)
    excavation_bounds = _aabb(excavation_points)
    if excavation_bounds is None:
        residual = CandidateBlockSystem(
            arrangement=original.arrangement,
            shells=original.shells,
            blocks=original.blocks,
            model_revision=original.model_revision,
        )
        lineage = tuple(
            BlockLineageEntry(
                parent_block_ids=(block.block_id,),
                child_block_ids=(block.block_id,),
                change_type="unchanged",
            )
            for block in original.blocks
        )
        return ExcavationCandidateResult(
            candidate_system=residual,
            lineage=lineage,
        )

    excavation_minimum, excavation_maximum = excavation_bounds
    spatial_index = BoundingBoxIndex()
    for block in original.blocks:
        outer_shell = next(
            (
                shell
                for shell in original.shells
                if shell.shell_id == block.outer_shell_id
            ),
            None,
        )
        if outer_shell is None:
            continue
        block_points = _shell_points(original, outer_shell)
        block_bounds = _aabb(block_points)
        if block_bounds is None:
            continue
        box = BoundingBox(
            minimum=tuple(float(value) for value in block_bounds[0]),
            maximum=tuple(float(value) for value in block_bounds[1]),
        )
        spatial_index.add(int(block.block_id), box)
    excavation_box = BoundingBox(
        minimum=tuple(float(value) for value in excavation_minimum),
        maximum=tuple(float(value) for value in excavation_maximum),
    )
    candidate_block_ids = set(
        BlockId(identifier)
        for identifier in spatial_index.query(excavation_box)
    )
    outer_groups: list[tuple[PolyhedronChunk, ...]] = []
    cavities_by_group: list[tuple[PolyhedronChunk, ...]] = []
    pending_lineage: list[tuple[BlockId, str, int, int]] = []
    next_block_id = 0
    affected = False

    for block in original.blocks:
        if block.block_id not in candidate_block_ids:
            outer_shell = next(
                (
                    shell
                    for shell in original.shells
                    if shell.shell_id == block.outer_shell_id
                ),
                None,
            )
            if outer_shell is not None:
                cavities = tuple(
                    _shell_chunk(
                        original,
                        next(
                            shell
                            for shell in original.shells
                            if shell.shell_id == cavity_id
                        ),
                    )
                    for cavity_id in block.cavity_shell_ids
                    if any(shell.shell_id == cavity_id for shell in original.shells)
                )
                outer_groups.append((_shell_chunk(original, outer_shell),))
                cavities_by_group.append(cavities)
                pending_lineage.append(
                    (block.block_id, "unchanged", next_block_id, next_block_id + 1)
                )
                next_block_id += 1
            continue
        outer_shell = next(
            (
                shell
                for shell in original.shells
                if shell.shell_id == block.outer_shell_id
            ),
            None,
        )
        if outer_shell is None:
            continue
        block_points = _shell_points(original, outer_shell)
        block_bounds = _aabb(block_points)
        if block_bounds is None:
            continue
        block_minimum, block_maximum = block_bounds
        overlap = _overlap_bounds(
            block_minimum,
            block_maximum,
            excavation_minimum,
            excavation_maximum,
            tolerance,
        )
        if overlap is None:
            cavities = tuple(
                _shell_chunk(
                    original,
                    next(
                        shell
                        for shell in original.shells
                        if shell.shell_id == cavity_id
                    ),
                )
                for cavity_id in block.cavity_shell_ids
                if any(shell.shell_id == cavity_id for shell in original.shells)
            )
            outer_groups.append((_shell_chunk(original, outer_shell),))
            cavities_by_group.append(cavities)
            pending_lineage.append(
                (block.block_id, "unchanged", next_block_id, next_block_id + 1)
            )
            next_block_id += 1
            continue

        affected = True
        outer_chunk = _shell_chunk(original, outer_shell)
        block_box = _axis_aligned_box(block_points, tolerance)
        excavation_box = _axis_aligned_box(excavation_points, tolerance)
        if block_box is not None and excavation_box is not None:
            change_type, residual_chunks, cavity_chunks = _box_difference(
                block_minimum,
                block_maximum,
                excavation_minimum,
                excavation_maximum,
                tolerance,
            )
            if change_type == "unchanged":
                cavities = tuple(
                    _shell_chunk(
                        original,
                        next(
                            shell
                            for shell in original.shells
                            if shell.shell_id == cavity_id
                        ),
                    )
                    for cavity_id in block.cavity_shell_ids
                    if any(shell.shell_id == cavity_id for shell in original.shells)
                )
                outer_groups.append((outer_chunk,))
                cavities_by_group.append(cavities)
                pending_lineage.append(
                    (block.block_id, "unchanged", next_block_id, next_block_id + 1)
                )
                next_block_id += 1
                continue
            if change_type == "removed":
                pending_lineage.append((block.block_id, "removed", next_block_id, next_block_id))
                continue
            preserved_residual = tuple(
                _preserve_chunk_sources(
                    chunk,
                    original,
                    outer_shell,
                    tolerance,
                )
                for chunk in residual_chunks
            )
            if change_type == "split":
                start = next_block_id
                for residual_chunk in preserved_residual:
                    outer_groups.append((residual_chunk,))
                    cavities_by_group.append(())
                    next_block_id += 1
                pending_lineage.append(
                    (block.block_id, "split", start, next_block_id)
                )
            else:
                start = next_block_id
                outer_groups.append(preserved_residual)
                cavities_by_group.append(tuple(cavity_chunks))
                next_block_id += 1
                pending_lineage.append(
                    (block.block_id, "modified", start, next_block_id)
                )
            continue

        hole_profile = _profile_hole_for_y_axis(
            excavation,
            float(block_minimum[1]),
            float(block_maximum[1]),
        )
        if hole_profile is not None:
            clipped_cavity = _clip_polyhedron_to_box(
                _solid_chunk(excavation),
                block_minimum,
                block_maximum,
                tolerance,
            )
            if clipped_cavity is None:
                outer_groups.append((outer_chunk,))
                cavities_by_group.append(())
            else:
                outer_groups.append((outer_chunk,))
                cavities_by_group.append((clipped_cavity,))
            pending_lineage.append(
                (block.block_id, "modified", next_block_id, next_block_id + 1)
            )
            next_block_id += 1
            continue

        change_type, residual_chunks = _convex_difference(
            outer_chunk,
            excavation,
            original,
            outer_shell,
            tolerance,
        )
        if change_type == "unchanged":
            cavities = tuple(
                _shell_chunk(
                    original,
                    next(
                        shell
                        for shell in original.shells
                        if shell.shell_id == cavity_id
                    ),
                )
                for cavity_id in block.cavity_shell_ids
                if any(shell.shell_id == cavity_id for shell in original.shells)
            )
            outer_groups.append((outer_chunk,))
            cavities_by_group.append(cavities)
            pending_lineage.append(
                (block.block_id, "unchanged", next_block_id, next_block_id + 1)
            )
            next_block_id += 1
            continue
        if change_type == "removed":
            pending_lineage.append((block.block_id, "removed", next_block_id, next_block_id))
            continue
        start = next_block_id
        if len(residual_chunks) > 1:
            for residual_chunk in residual_chunks:
                outer_groups.append((residual_chunk,))
                cavities_by_group.append(())
                next_block_id += 1
            pending_lineage.append(
                (block.block_id, "split", start, next_block_id)
            )
        else:
            outer_groups.append(residual_chunks)
            cavities_by_group.append(())
            next_block_id += 1
            pending_lineage.append(
                (block.block_id, "modified", start, next_block_id)
            )

    if not affected:
        lineage = tuple(
            BlockLineageEntry(
                parent_block_ids=(block.block_id,),
                child_block_ids=(block.block_id,),
                change_type="unchanged",
            )
            for block in original.blocks
        )
        residual = CandidateBlockSystem(
            arrangement=original.arrangement,
            shells=original.shells,
            blocks=original.blocks,
            model_revision=original.model_revision,
        )
        return ExcavationCandidateResult(
            candidate_system=residual,
            lineage=lineage,
        )

    model_revision = f"{original.model_revision}:excavation:{stage_id}"
    residual_system = _build_candidate_system(
        tuple(outer_groups),
        tuple(cavities_by_group),
        model_revision=model_revision,
        tolerance=tolerance,
    )
    lineage = tuple(
        BlockLineageEntry(
            parent_block_ids=(parent_id,),
            child_block_ids=tuple(
                BlockId(child_index)
                for child_index in range(start_index, end_index)
            ),
            change_type=change_type,
        )
        for parent_id, change_type, start_index, end_index
        in pending_lineage
    )
    return ExcavationCandidateResult(
        candidate_system=residual_system,
        lineage=tuple(lineage),
    )
