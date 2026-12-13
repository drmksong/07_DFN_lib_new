"""Visualization export adapters."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping, Protocol, Sequence
import xml.etree.ElementTree as ET

import numpy as np

from rockblocks.adapters.output.result_io import ExportManifest
from rockblocks.domain.blocks import (
    CandidateBlockSystem,
    ValidatedBlockSystem,
)
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.enums import (
    BoundaryRole,
    FracturePatchRole,
    OperationStatus,
    Severity,
)
from rockblocks.domain.excavation import BlockLineageEntry
from rockblocks.domain.geometry import EllipseRegion, PolygonRegion, SurfaceRegion
from rockblocks.domain.ids import FaceId
from rockblocks.domain.results import OperationResult
from rockblocks.geometry._triangulation import (
    _triangulate_polygon_3d,
    triangulate_polygon_with_holes_2d,
)


ScalarValue = int | float | str


@dataclass(frozen=True, slots=True)
class VisualizationMeshLayer:
    name: str
    points: np.ndarray
    triangles: tuple[tuple[int, int, int], ...]
    cell_scalars: Mapping[str, tuple[ScalarValue, ...]]

    def __post_init__(self) -> None:
        points = np.asarray(self.points, dtype=np.float64)
        if points.ndim != 2 or points.shape[1] != 3:
            raise ValueError("Visualization mesh points must be an Nx3 array")
        if not np.all(np.isfinite(points)):
            raise ValueError("Visualization mesh points must be finite")
        object.__setattr__(self, "points", points)
        object.__setattr__(
            self,
            "cell_scalars",
            MappingProxyType(dict(self.cell_scalars)),
        )


@dataclass(frozen=True, slots=True)
class VisualizationMeshBundle:
    model_revision: str
    layers: tuple[VisualizationMeshLayer, ...]


class VisualizationExporter(Protocol):
    def export(
        self,
        system: CandidateBlockSystem | ValidatedBlockSystem,
        destination: Path,
        *,
        embedding: FractureEmbeddingResult | None = None,
        lineage: Sequence[BlockLineageEntry] = (),
    ) -> OperationResult[ExportManifest]:
        ...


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


def _candidate(system: CandidateBlockSystem | ValidatedBlockSystem) -> CandidateBlockSystem:
    if isinstance(system, ValidatedBlockSystem):
        return system.candidate_system
    return system


def _loop_coordinates(
    edge_ids: tuple[int, ...],
    orientation: int,
    edges: Mapping[int, object],
    vertices: Mapping[int, np.ndarray],
) -> list[np.ndarray] | None:
    coordinates: list[np.ndarray] = []
    for edge_id in edge_ids:
        edge = edges.get(int(edge_id))
        if edge is None:
            return None
        point = vertices.get(int(edge.start_vertex_id))
        if point is None:
            return None
        coordinates.append(point)
    if len(coordinates) < 3:
        return None
    if orientation != 1:
        coordinates.reverse()
    return coordinates


def _shell_signed_volume(
    candidate: CandidateBlockSystem,
    shell_id: object,
) -> float | None:
    shell = next(
        (
            item
            for item in candidate.shells
            if int(item.shell_id) == int(shell_id)
        ),
        None,
    )
    if shell is None:
        return None
    vertices = {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in candidate.arrangement.network.vertices.vertices
    }
    edges = {
        int(edge.edge_id): edge
        for edge in candidate.arrangement.network.edges
    }
    faces = {
        int(face.face_id): face
        for face in candidate.arrangement.faces
    }
    triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for face_use in shell.face_uses:
        face = faces.get(int(face_use.face_id))
        if face is None:
            return None
        outer = _loop_coordinates(
            tuple(int(edge_id) for edge_id in face.outer_loop.edge_ids),
            face_use.orientation,
            edges,
            vertices,
        )
        if outer is None:
            return None
        holes: list[list[np.ndarray]] = []
        for inner_loop in face.inner_loops:
            hole = _loop_coordinates(
                tuple(int(edge_id) for edge_id in inner_loop.edge_ids),
                face_use.orientation,
                edges,
                vertices,
            )
            if hole is None:
                return None
            holes.append(hole)
        face_triangles = _triangulate_polygon_3d(
            outer,
            hole_coords_list=holes,
        )
        if face_triangles is None:
            return None
        triangles.extend(face_triangles)
    if not triangles:
        return None

    reference = triangles[0][0]
    volume = 0.0
    for first, second, third in triangles:
        relative_first = first - reference
        relative_second = second - reference
        relative_third = third - reference
        volume += float(
            np.dot(
                relative_first,
                np.cross(relative_second, relative_third),
            )
        ) / 6.0
    return float(volume)


def _block_volume(candidate: CandidateBlockSystem, block_id: object) -> float | None:
    block = next(
        (
            item
            for item in candidate.blocks
            if int(item.block_id) == int(block_id)
        ),
        None,
    )
    if block is None:
        return None
    outer_volume = _shell_signed_volume(candidate, block.outer_shell_id)
    if outer_volume is None:
        return None
    volume = float(outer_volume)
    for cavity_id in block.cavity_shell_ids:
        cavity_volume = _shell_signed_volume(candidate, cavity_id)
        if cavity_volume is None:
            return None
        volume += float(cavity_volume)
    if not math.isfinite(volume):
        return None
    return float(volume)


def _lineage_by_child(
    lineage: Sequence[BlockLineageEntry],
) -> dict[int, str]:
    result: dict[int, str] = {}
    for entry in lineage:
        for child_id in entry.child_block_ids:
            result[int(child_id)] = entry.change_type
    return result


class _MeshBuilder:
    def __init__(self) -> None:
        self._points: list[np.ndarray] = []
        self._triangles: list[tuple[int, int, int]] = []
        self._keys: dict[tuple[int, int, int], int] = {}
        self._cell_scalars: dict[str, list[ScalarValue]] = {}

    def _point_key(self, point: np.ndarray) -> tuple[int, int, int]:
        return (
            int(round(float(point[0]) * 1e12)),
            int(round(float(point[1]) * 1e12)),
            int(round(float(point[2]) * 1e12)),
        )

    def add_triangle(
        self,
        first: np.ndarray,
        second: np.ndarray,
        third: np.ndarray,
        *,
        scalar_values: Mapping[str, ScalarValue],
    ) -> bool:
        first_array = np.asarray(first, dtype=np.float64)
        second_array = np.asarray(second, dtype=np.float64)
        third_array = np.asarray(third, dtype=np.float64)
        if not all(
            np.all(np.isfinite(point))
            for point in (first_array, second_array, third_array)
        ):
            return False

        indices: list[int] = []
        for point in (first_array, second_array, third_array):
            key = self._point_key(point)
            index = self._keys.get(key)
            if index is None:
                index = len(self._points)
                self._keys[key] = index
                self._points.append(point.copy())
            indices.append(index)
        if len(set(indices)) < 3:
            return False
        self._triangles.append((indices[0], indices[1], indices[2]))
        for name, value in scalar_values.items():
            self._cell_scalars.setdefault(name, []).append(value)
        return True

    def build(
        self,
        name: str,
    ) -> VisualizationMeshLayer:
        points = (
            np.asarray(self._points, dtype=np.float64)
            if self._points
            else np.zeros((0, 3), dtype=np.float64)
        )
        triangle_count = len(self._triangles)
        cell_scalars: dict[str, tuple[ScalarValue, ...]] = {}
        for scalar_name, values in self._cell_scalars.items():
            if len(values) != triangle_count:
                raise ValueError(
                    f"Scalar {scalar_name} length {len(values)} "
                    f"does not match triangle count {triangle_count}"
                )
            cell_scalars[scalar_name] = tuple(values)
        return VisualizationMeshLayer(
            name=name,
            points=points,
            triangles=tuple(self._triangles),
            cell_scalars=cell_scalars,
        )


def _block_mesh(
    candidate: CandidateBlockSystem,
    lineage: Sequence[BlockLineageEntry],
) -> VisualizationMeshLayer:
    builder = _MeshBuilder()
    lineage_by_child = _lineage_by_child(lineage)
    vertices = {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in candidate.arrangement.network.vertices.vertices
    }
    edges = {
        int(edge.edge_id): edge
        for edge in candidate.arrangement.network.edges
    }
    faces = {
        int(face.face_id): face
        for face in candidate.arrangement.faces
    }
    shells = {
        int(shell.shell_id): shell
        for shell in candidate.shells
    }

    lineage_code = {
        "unchanged": 0,
        "modified": 1,
        "split": 2,
        "removed": 3,
    }
    for block in candidate.blocks:
        block_id = int(block.block_id)
        change_type = lineage_by_child.get(block_id, "unchanged")
        volume = _block_volume(candidate, block.block_id)
        block_volume = 0.0 if volume is None else float(volume)
        shell_ids = (
            (int(block.outer_shell_id), 1),
            *((int(shell_id), 0) for shell_id in block.cavity_shell_ids),
        )
        for shell_id, shell_kind in shell_ids:
            shell = shells.get(shell_id)
            if shell is None:
                continue
            for face_use in shell.face_uses:
                face = faces.get(int(face_use.face_id))
                if face is None:
                    continue
                outer = _loop_coordinates(
                    tuple(int(edge_id) for edge_id in face.outer_loop.edge_ids),
                    face_use.orientation,
                    edges,
                    vertices,
                )
                if outer is None:
                    continue
                holes: list[list[np.ndarray]] = []
                valid_holes = True
                for inner_loop in face.inner_loops:
                    hole = _loop_coordinates(
                        tuple(int(edge_id) for edge_id in inner_loop.edge_ids),
                        face_use.orientation,
                        edges,
                        vertices,
                    )
                    if hole is None:
                        valid_holes = False
                        break
                    holes.append(hole)
                if not valid_holes:
                    continue
                triangles = _triangulate_polygon_3d(
                    outer,
                    hole_coords_list=holes,
                )
                if triangles is None:
                    continue
                for first, second, third in triangles:
                    builder.add_triangle(
                        first,
                        second,
                        third,
                        scalar_values={
                            "block_id": block_id,
                            "block_volume_m3": block_volume,
                            "lineage_change": change_type,
                            "lineage_change_code": lineage_code[change_type],
                            "shell_kind": shell_kind,
                            "shell_kind_name": "outer" if shell_kind == 1 else "cavity",
                        },
                    )
    return builder.build("blocks")


def _boundary_role_name(role: BoundaryRole) -> str:
    return role.name


def _boundary_role_code(roles: frozenset[BoundaryRole]) -> tuple[int, str]:
    if not roles:
        return 0, "NONE"
    if len(roles) > 1:
        return 4, "+".join(sorted(_boundary_role_name(role) for role in roles))
    role = next(iter(roles))
    if role == BoundaryRole.ORIGINAL_EXTERIOR:
        return 1, "ORIGINAL_EXTERIOR"
    if role == BoundaryRole.JOINT_INTERFACE:
        return 2, "JOINT_INTERFACE"
    if role == BoundaryRole.EXCAVATION_FREE_FACE:
        return 3, "EXCAVATION_FREE_FACE"
    return 0, "NONE"


def _face_patch_mesh(
    candidate: CandidateBlockSystem,
    face_id: FaceId,
    *,
    role_name: str,
    role_code: int,
) -> VisualizationMeshLayer:
    builder = _MeshBuilder()
    face = next(
        (
            item
            for item in candidate.arrangement.faces
            if int(item.face_id) == int(face_id)
        ),
        None,
    )
    if face is None:
        return builder.build("boundary_interfaces")

    vertices = {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in candidate.arrangement.network.vertices.vertices
    }
    edges = {
        int(edge.edge_id): edge
        for edge in candidate.arrangement.network.edges
    }
    face_use = next(
        (
            item
            for shell in candidate.shells
            for item in shell.face_uses
            if int(item.face_id) == int(face_id)
        ),
        None,
    )
    orientation = 1 if face_use is None else face_use.orientation
    outer = _loop_coordinates(
        tuple(int(edge_id) for edge_id in face.outer_loop.edge_ids),
        orientation,
        edges,
        vertices,
    )
    if outer is None:
        return builder.build("boundary_interfaces")
    holes: list[list[np.ndarray]] = []
    for inner_loop in face.inner_loops:
        hole = _loop_coordinates(
            tuple(int(edge_id) for edge_id in inner_loop.edge_ids),
            orientation,
            edges,
            vertices,
        )
        if hole is None:
            return builder.build("boundary_interfaces")
        holes.append(hole)
    triangles = _triangulate_polygon_3d(
        outer,
        hole_coords_list=holes,
    )
    if triangles is None:
        return builder.build("boundary_interfaces")
    for first, second, third in triangles:
        builder.add_triangle(
            first,
            second,
            third,
            scalar_values={
                "face_id": int(face_id),
                "boundary_role_code": role_code,
                "boundary_role": role_name,
            },
        )
    return builder.build("boundary_interfaces")


def _boundary_mesh(
    system: CandidateBlockSystem | ValidatedBlockSystem,
) -> VisualizationMeshLayer:
    candidate = _candidate(system)
    if not isinstance(system, ValidatedBlockSystem):
        return _MeshBuilder().build("boundary_interfaces")

    builder = _MeshBuilder()
    for interface in system.interfaces:
        role_code, role_name = _boundary_role_code(interface.boundary_roles)
        face_mesh = _face_patch_mesh(
            candidate,
            interface.face_id,
            role_name=role_name,
            role_code=role_code,
        )
        point_offset = len(builder._points)
        point_key_to_new_index: dict[tuple[int, int, int], int] = {}
        for old_index, old_point in enumerate(face_mesh.points):
            point_key = (
                int(round(float(old_point[0]) * 1e12)),
                int(round(float(old_point[1]) * 1e12)),
                int(round(float(old_point[2]) * 1e12)),
            )
            global_index = next(
                (
                    index
                    for index, existing in enumerate(builder._points)
                    if (
                        int(round(float(existing[0]) * 1e12)),
                        int(round(float(existing[1]) * 1e12)),
                        int(round(float(existing[2]) * 1e12)),
                    )
                    == point_key
                ),
                None,
            )
            if global_index is None:
                global_index = len(builder._points)
                builder._points.append(np.asarray(old_point, dtype=np.float64).copy())
            point_key_to_new_index[point_key] = global_index
        for triangle_index, triangle in enumerate(face_mesh.triangles):
            old_indices = triangle
            for old_index in old_indices:
                old_point = face_mesh.points[old_index]
                point_key = (
                    int(round(float(old_point[0]) * 1e12)),
                    int(round(float(old_point[1]) * 1e12)),
                    int(round(float(old_point[2]) * 1e12)),
                )
                if point_key not in point_key_to_new_index:
                    continue
            new_triangle = (
                point_key_to_new_index[
                    (
                        int(round(float(face_mesh.points[triangle[0]][0]) * 1e12)),
                        int(round(float(face_mesh.points[triangle[0]][1]) * 1e12)),
                        int(round(float(face_mesh.points[triangle[0]][2]) * 1e12)),
                    )
                ],
                point_key_to_new_index[
                    (
                        int(round(float(face_mesh.points[triangle[1]][0]) * 1e12)),
                        int(round(float(face_mesh.points[triangle[1]][1]) * 1e12)),
                        int(round(float(face_mesh.points[triangle[1]][2]) * 1e12)),
                    )
                ],
                point_key_to_new_index[
                    (
                        int(round(float(face_mesh.points[triangle[2]][0]) * 1e12)),
                        int(round(float(face_mesh.points[triangle[2]][1]) * 1e12)),
                        int(round(float(face_mesh.points[triangle[2]][2]) * 1e12)),
                    )
                ],
            )
            builder._triangles.append(new_triangle)
            for scalar_name, values in face_mesh.cell_scalars.items():
                if len(values) > triangle_index:
                    builder._cell_scalars.setdefault(scalar_name, []).append(
                        values[triangle_index]
                    )
    return builder.build("boundary_interfaces")


def _patch_role(patch_role: FracturePatchRole | str) -> tuple[int, str]:
    if isinstance(patch_role, FracturePatchRole):
        value = patch_role.value
    else:
        value = str(patch_role).lower()
    if value in {"internal"}:
        return 0, "INTERNAL"
    if value in {"shared_interface", "shared"}:
        return 1, "SHARED"
    if value in {"exposed", "boundary"}:
        return 2, "BOUNDARY"
    if value in {"lower_dimensional_contact"}:
        return 3, "LOWER_DIMENSIONAL_CONTACT"
    return 4, "UNCERTAIN"


def _surface_region_mesh(
    region: SurfaceRegion,
) -> tuple[np.ndarray, tuple[tuple[int, int, int], ...]] | None:
    if isinstance(region, PolygonRegion):
        outer_uv = np.asarray(region.outer_loop_uv, dtype=np.float64)
        hole_uv = tuple(
            np.asarray(loop, dtype=np.float64)
            for loop in region.hole_loops_uv
        )
        triangles = triangulate_polygon_with_holes_2d(
            outer_uv,
            hole_uv,
        )
        if triangles is None:
            return None
        basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
        origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
        uv_points: list[np.ndarray] = []
        point_lookup: dict[tuple[int, int], int] = {}
        for triangle in triangles:
            for uv in triangle:
                key = (
                    int(round(float(uv[0]) * 1e12)),
                    int(round(float(uv[1]) * 1e12)),
                )
                if key not in point_lookup:
                    point_lookup[key] = len(uv_points)
                    uv_points.append(np.asarray(uv, dtype=np.float64))
        points = np.asarray(
            [
                origin
                + float(uv[0]) * basis[:, 0]
                + float(uv[1]) * basis[:, 1]
                for uv in uv_points
            ],
            dtype=np.float64,
        )
        mesh_triangles: list[tuple[int, int, int]] = []
        for triangle in triangles:
            indices = []
            for uv in triangle:
                key = (
                    int(round(float(uv[0]) * 1e12)),
                    int(round(float(uv[1]) * 1e12)),
                )
                indices.append(point_lookup[key])
            if len(set(indices)) == 3:
                mesh_triangles.append((indices[0], indices[1], indices[2]))
        return points, tuple(mesh_triangles)

    if isinstance(region, EllipseRegion):
        segments = 32
        angles = 2.0 * math.pi * np.arange(segments, dtype=np.float64) / segments
        outer_uv = np.column_stack(
            (
                region.semi_major_m * np.cos(angles),
                region.semi_minor_m * np.sin(angles),
            )
        )
        basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
        origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
        points = np.asarray(
            [
                origin
                + np.zeros(3, dtype=np.float64)
            ]
            + [
                origin
                + float(uv[0]) * basis[:, 0]
                + float(uv[1]) * basis[:, 1]
                for uv in outer_uv
            ],
            dtype=np.float64,
        )
        triangles = tuple(
            (0, index + 1, ((index + 1) % segments) + 1)
            for index in range(segments)
        )
        return points, triangles
    return None


def _source_joint_hash(source_joint_id: str) -> int:
    digest = hashlib.sha1(source_joint_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big", signed=False)


def _fracture_mesh(
    embedding: FractureEmbeddingResult | None,
) -> VisualizationMeshLayer:
    builder = _MeshBuilder()
    if embedding is None:
        return builder.build("fracture_patches")

    for patch_index, patch in enumerate(embedding.patches):
        mesh = _surface_region_mesh(patch.region)
        if mesh is None:
            continue
        patch_points, patch_triangles = mesh
        role_code, role_name = _patch_role(patch.role)
        source_joint_id = str(patch.source_joint_id)
        for triangle in patch_triangles:
            builder.add_triangle(
                patch_points[triangle[0]],
                patch_points[triangle[1]],
                patch_points[triangle[2]],
                scalar_values={
                    "patch_index": patch_index,
                    "block_id": int(patch.block_id),
                    "fracture_patch_role_code": role_code,
                    "fracture_patch_role": role_name,
                    "source_joint_id": source_joint_id,
                    "source_joint_id_hash32": _source_joint_hash(source_joint_id),
                },
            )
    return builder.build("fracture_patches")


def build_visualization_mesh_bundle(
    system: CandidateBlockSystem | ValidatedBlockSystem,
    *,
    embedding: FractureEmbeddingResult | None = None,
    lineage: Sequence[BlockLineageEntry] = (),
) -> VisualizationMeshBundle:
    candidate = _candidate(system)
    model_revision = candidate.model_revision
    return VisualizationMeshBundle(
        model_revision=model_revision,
        layers=(
            _block_mesh(candidate, lineage),
            _boundary_mesh(system),
            _fracture_mesh(embedding),
        ),
    )


def _xml_text(value: ScalarValue) -> str:
    if isinstance(value, float):
        return format(value, ".9g")
    return str(value)


def _write_vtp(
    path: Path,
    layer: VisualizationMeshLayer,
) -> None:
    vtk_file = ET.Element(
        "VTKFile",
        {
            "type": "PolyData",
            "version": "0.1",
            "byte_order": "LittleEndian",
        },
    )
    poly_data = ET.SubElement(vtk_file, "PolyData")
    piece = ET.SubElement(
        poly_data,
        "Piece",
        {
            "NumberOfPoints": str(len(layer.points)),
            "NumberOfVerts": "0",
            "NumberOfLines": "0",
            "NumberOfStrips": "0",
            "NumberOfPolys": str(len(layer.triangles)),
        },
    )

    points = ET.SubElement(piece, "Points")
    point_array = ET.SubElement(
        points,
        "DataArray",
        {
            "type": "Float32",
            "Name": "Points",
            "NumberOfComponents": "3",
            "format": "ascii",
        },
    )
    if len(layer.points) == 0:
        point_array.text = ""
    else:
        point_array.text = " ".join(
            _xml_text(component)
            for point in layer.points
            for component in point
        )

    polys = ET.SubElement(piece, "Polys")
    connectivity = ET.SubElement(
        polys,
        "DataArray",
        {
            "type": "Int32",
            "Name": "connectivity",
            "format": "ascii",
        },
    )
    offsets = ET.SubElement(
        polys,
        "DataArray",
        {
            "type": "Int32",
            "Name": "offsets",
            "format": "ascii",
        },
    )
    connectivity.text = " ".join(
        str(index)
        for triangle in layer.triangles
        for index in triangle
    )
    offsets.text = " ".join(
        str((triangle_index + 1) * 3)
        for triangle_index in range(len(layer.triangles))
    )

    if layer.cell_scalars:
        cell_data = ET.SubElement(piece, "CellData")
        for scalar_name, values in layer.cell_scalars.items():
            if not values:
                continue
            if all(isinstance(value, str) for value in values):
                data_type = "String"
                number_of_components = "1"
                text_payload = " ".join(
                    str(byte)
                    for value in values
                    for byte in (str(value).encode("utf-8") + b"\x00")
                )
            elif all(isinstance(value, int) and not isinstance(value, bool) for value in values):
                data_type = "Int32"
                number_of_components = "1"
                text_payload = " ".join(_xml_text(value) for value in values)
            else:
                data_type = "Float32"
                number_of_components = "1"
                text_payload = " ".join(_xml_text(value) for value in values)
            scalar_array = ET.SubElement(
                cell_data,
                "DataArray",
                {
                    "type": data_type,
                    "Name": scalar_name,
                    "NumberOfComponents": number_of_components,
                    "format": "ascii",
                },
            )
            scalar_array.text = text_payload

    ET.indent(vtk_file, space="  ")
    ET.ElementTree(vtk_file).write(
        path,
        encoding="utf-8",
        xml_declaration=True,
        short_empty_elements=True,
    )


def _write_vtm(
    path: Path,
    bundle: VisualizationMeshBundle,
    vtp_names: Sequence[str],
) -> None:
    vtk_file = ET.Element(
        "VTKFile",
        {
            "type": "vtkMultiBlockDataSet",
            "version": "1.0",
            "byte_order": "LittleEndian",
        },
    )
    multiblock = ET.SubElement(vtk_file, "vtkMultiBlockDataSet")
    for index, (layer, vtp_name) in enumerate(zip(bundle.layers, vtp_names)):
        block = ET.SubElement(
            multiblock,
            "Block",
            {
                "index": str(index),
                "name": layer.name,
            },
        )
        ET.SubElement(
            block,
            "DataSet",
            {
                "index": "0",
                "file": vtp_name,
            },
        )
    ET.indent(vtk_file, space="  ")
    ET.ElementTree(vtk_file).write(
        path,
        encoding="utf-8",
        xml_declaration=True,
        short_empty_elements=True,
    )


class VtkVisualizationExporter:
    """Pure-Python VTK XML exporter implementing VisualizationExporter."""

    def export(
        self,
        system: CandidateBlockSystem | ValidatedBlockSystem,
        destination: Path,
        *,
        embedding: FractureEmbeddingResult | None = None,
        lineage: Sequence[BlockLineageEntry] = (),
    ) -> OperationResult[ExportManifest]:
        destination = Path(destination)
        if destination.exists() and not destination.is_dir():
            return _failed(
                "adapters.visualization.export",
                "INVALID_DESTINATION",
                f"Visualization destination is not a directory: {destination}",
            )
        try:
            destination.mkdir(parents=True, exist_ok=True)
            bundle = build_visualization_mesh_bundle(
                system,
                embedding=embedding,
                lineage=lineage,
            )
            vtp_names = (
                "blocks.vtp",
                "boundary_interfaces.vtp",
                "fracture_patches.vtp",
            )
            for layer, vtp_name in zip(bundle.layers, vtp_names):
                _write_vtp(destination / vtp_name, layer)
            vtm_name = "visualization.vtm"
            _write_vtm(
                destination / vtm_name,
                bundle,
                vtp_names,
            )
            manifest = ExportManifest(
                format_name="rockblocks-vtk-xml",
                format_version="s3.v1",
                model_revision=bundle.model_revision,
                file_refs=(vtm_name, *vtp_names),
                limitations=(
                    "VTK XML PolyData export uses triangles; "
                    "block volumes use signed shell sums.",
                    "Cell scalar source_joint_id_hash32 is a stable 32-bit lookup key; "
                    "source_joint_id retains the original string.",
                ),
            )
            return OperationResult.ok(manifest)
        except (OSError, TypeError, ValueError) as exc:
            return _failed(
                "adapters.visualization.export",
                "VISUALIZATION_EXPORT_FAILED",
                f"Could not export VTK visualization: {exc}",
            )


def export_vtk_visualization(
    system: CandidateBlockSystem | ValidatedBlockSystem,
    destination: Path,
    *,
    embedding: FractureEmbeddingResult | None = None,
    lineage: Sequence[BlockLineageEntry] = (),
) -> OperationResult[ExportManifest]:
    return VtkVisualizationExporter().export(
        system,
        destination,
        embedding=embedding,
        lineage=lineage,
    )
