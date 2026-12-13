"""Paper benchmark metrics for rock-block reconstruction and excavation."""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping, Protocol, Sequence

import numpy as np

from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.enums import (
    BoundaryRole,
    CheckStatus,
    FracturePatchRole,
    OperationStatus,
    Severity,
)
from rockblocks.domain.excavation import BlockLineageEntry
from rockblocks.domain.geometry import EllipseRegion, PolygonRegion, SurfaceRegion
from rockblocks.domain.ids import FaceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.verification import VerificationReport
from rockblocks.geometry._triangulation import (
    _triangulate_polygon_3d,
    triangulate_polygon_with_holes_2d,
)
from rockblocks.geometry.backend.protocol import GeometryBackend


@dataclass(frozen=True, slots=True)
class PaperVolumeStatistics:
    minimum_m3: float | None
    maximum_m3: float | None
    mean_m3: float | None
    total_m3: float


@dataclass(frozen=True, slots=True)
class PaperBoundaryRoleMetrics:
    face_count: int
    area_m2: float


@dataclass(frozen=True, slots=True)
class PaperFractureBalanceMetrics:
    source_area_m2: float | None
    patch_area_m2_by_role: Mapping[str, float]
    patch_area_total_m2: float
    preservation_rate: float | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "patch_area_m2_by_role",
            MappingProxyType(dict(self.patch_area_m2_by_role)),
        )


@dataclass(frozen=True, slots=True)
class PaperBenchmarkMetrics:
    block_count: int
    block_volumes: PaperVolumeStatistics
    original_rock_volume_m3: float | None
    rock_volume_conservation_delta_m3: float | None
    rock_volume_conservation_relative: float | None
    cavity_or_concave_block_count: int
    boundary_roles: Mapping[str, PaperBoundaryRoleMetrics]
    fracture_balance: PaperFractureBalanceMetrics
    lineage_distribution: Mapping[str, int]
    verification_gate_pass: bool
    stage_durations_s: Mapping[str, float]
    metric_limitations: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "block_volumes",
            PaperVolumeStatistics(
                minimum_m3=self.block_volumes.minimum_m3,
                maximum_m3=self.block_volumes.maximum_m3,
                mean_m3=self.block_volumes.mean_m3,
                total_m3=self.block_volumes.total_m3,
            ),
        )
        object.__setattr__(
            self,
            "boundary_roles",
            MappingProxyType(dict(self.boundary_roles)),
        )
        object.__setattr__(
            self,
            "lineage_distribution",
            MappingProxyType(dict(self.lineage_distribution)),
        )
        object.__setattr__(
            self,
            "stage_durations_s",
            MappingProxyType(dict(self.stage_durations_s)),
        )

    def to_dict(self) -> dict[str, object]:
        boundary_roles = {
            role: {
                "face_count": values.face_count,
                "area_m2": values.area_m2,
            }
            for role, values in self.boundary_roles.items()
        }
        return {
            "block_count": self.block_count,
            "block_volume_statistics": {
                "minimum_m3": self.block_volumes.minimum_m3,
                "maximum_m3": self.block_volumes.maximum_m3,
                "mean_m3": self.block_volumes.mean_m3,
                "total_m3": self.block_volumes.total_m3,
            },
            "rock_volume_conservation": {
                "original_rock_volume_m3": self.original_rock_volume_m3,
                "delta_m3": self.rock_volume_conservation_delta_m3,
                "relative": self.rock_volume_conservation_relative,
                "delta_v_m3": self.rock_volume_conservation_delta_m3,
            },
            "cavity_or_concave_block_count": self.cavity_or_concave_block_count,
            "boundary_roles": boundary_roles,
            "fracture_reembedding_area_balance": {
                "source_area_m2": self.fracture_balance.source_area_m2,
                "patch_area_m2_by_role": dict(
                    self.fracture_balance.patch_area_m2_by_role
                ),
                "patch_area_total_m2": self.fracture_balance.patch_area_total_m2,
                "preservation_rate": self.fracture_balance.preservation_rate,
            },
            "lineage_distribution": dict(self.lineage_distribution),
            "verification_gate_pass": self.verification_gate_pass,
            "stage_durations_s": dict(self.stage_durations_s),
            "metric_limitations": list(self.metric_limitations),
        }


@dataclass(frozen=True, slots=True)
class PaperMetricsExportManifest:
    metrics_json: Path
    metrics_csv: Path
    block_count: int
    verification_gate_pass: bool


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


def _finite_nonnegative(name: str, value: object) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be finite and non-negative")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be finite and non-negative") from exc
    if not math.isfinite(result) or result < 0.0:
        raise ValueError(f"{name} must be finite and non-negative")
    return result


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
        vertex = vertices.get(int(edge.start_vertex_id))
        if vertex is None:
            return None
        coordinates.append(vertex)
    if len(coordinates) < 3:
        return None
    if orientation != 1:
        coordinates.reverse()
    return coordinates


def _shell_signed_volume(validated: ValidatedBlockSystem, shell_id: object) -> float | None:
    candidate = validated.candidate_system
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
        for inner in face.inner_loops:
            hole = _loop_coordinates(
                tuple(int(edge_id) for edge_id in inner.edge_ids),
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


def _block_volumes(
    validated: ValidatedBlockSystem,
    backend: GeometryBackend | None,
) -> OperationResult[list[float]]:
    candidate = validated.candidate_system
    if backend is not None:
        shells = {int(shell.shell_id): shell for shell in candidate.shells}
        volumes: list[float] = []
        for block in candidate.blocks:
            outer = shells.get(int(block.outer_shell_id))
            if outer is None:
                return _failed(
                    "adapters.output.metrics",
                    "INVALID_EDGE_INCIDENCE",
                    f"Missing outer shell {block.outer_shell_id}",
                )
            measured = backend.measure_shell(outer, candidate.arrangement)
            if not measured.is_success or measured.value is None:
                return OperationResult.stop(
                    measured.status,
                    diagnostics=measured.diagnostics,
                )
            volume = float(measured.value.value)
            for cavity_id in block.cavity_shell_ids:
                cavity = shells.get(int(cavity_id))
                if cavity is None:
                    return _failed(
                        "adapters.output.metrics",
                        "INVALID_EDGE_INCIDENCE",
                        f"Missing cavity shell {cavity_id}",
                    )
                measured_cavity = backend.measure_shell(
                    cavity,
                    candidate.arrangement,
                )
                if not measured_cavity.is_success or measured_cavity.value is None:
                    return OperationResult.stop(
                        measured_cavity.status,
                        diagnostics=measured_cavity.diagnostics,
                    )
                volume += float(measured_cavity.value.value)
            if not math.isfinite(volume) or volume <= 0.0:
                return _failed(
                    "adapters.output.metrics",
                    "DEGENERATE_VOLUME",
                    f"Block {block.block_id} has non-positive or non-finite volume",
                )
            volumes.append(volume)
        return OperationResult.ok(volumes)

    volumes = []
    for block in candidate.blocks:
        outer_vol = _shell_signed_volume(validated, block.outer_shell_id)
        if outer_vol is None:
            return _failed(
                "adapters.output.metrics",
                "INVALID_EDGE_INCIDENCE",
                f"Could not measure outer shell {block.outer_shell_id}",
            )
        volume = float(outer_vol)
        for cavity_id in block.cavity_shell_ids:
            cavity_vol = _shell_signed_volume(validated, cavity_id)
            if cavity_vol is None:
                return _failed(
                    "adapters.output.metrics",
                    "INVALID_EDGE_INCIDENCE",
                    f"Could not measure cavity shell {cavity_id}",
                )
            volume += float(cavity_vol)
        if not math.isfinite(volume) or volume <= 0.0:
            return _failed(
                "adapters.output.metrics",
                "DEGENERATE_VOLUME",
                f"Block {block.block_id} has non-positive or non-finite volume",
            )
        volumes.append(volume)
    return OperationResult.ok(volumes)


def _triangle_area(first: np.ndarray, second: np.ndarray, third: np.ndarray) -> float:
        return 0.5 * float(
            np.linalg.norm(np.cross(second - first, third - first))
        )


def _face_patch_area(validated: ValidatedBlockSystem, face_id: FaceId) -> float | None:
        candidate = validated.candidate_system
        face = next(
            (
                item
                for item in candidate.arrangement.faces
                if int(item.face_id) == int(face_id)
            ),
            None,
        )
        if face is None:
            return None

        vertices = {
            int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
            for vertex in candidate.arrangement.network.vertices.vertices
        }
        edges = {
            int(edge.edge_id): edge
            for edge in candidate.arrangement.network.edges
        }

        shell_face_use = next(
            (
                face_use
                for shell in candidate.shells
                for face_use in shell.face_uses
                if int(face_use.face_id) == int(face_id)
            ),
            None,
        )
        orientation = 1 if shell_face_use is None else shell_face_use.orientation
        outer = _loop_coordinates(
            tuple(int(edge_id) for edge_id in face.outer_loop.edge_ids),
            orientation,
            edges,
            vertices,
        )
        if outer is None:
            return None
        holes: list[list[np.ndarray]] = []
        for inner in face.inner_loops:
            hole = _loop_coordinates(
                tuple(int(edge_id) for edge_id in inner.edge_ids),
                orientation,
                edges,
                vertices,
            )
            if hole is None:
                return None
            holes.append(hole)
        triangles = _triangulate_polygon_3d(
            outer,
            hole_coords_list=holes,
        )
        if triangles is None:
            return None
        area = sum(
            _triangle_area(first, second, third)
            for first, second, third in triangles
        )
        if not math.isfinite(area) or area < 0.0:
            return None
        return float(area)


def _polygon_is_concave(points_xyz: Sequence[np.ndarray]) -> bool:
        points = np.asarray(points_xyz, dtype=np.float64)
        if points.shape[0] < 4:
            return False
        normal = np.sum(
            np.cross(points, np.roll(points, -1, axis=0)),
            axis=0,
        )
        normal_norm = float(np.linalg.norm(normal))
        if normal_norm <= 1e-15:
            return False
        normal /= normal_norm
        candidates = (
            np.array((1.0, 0.0, 0.0), dtype=np.float64),
            np.array((0.0, 1.0, 0.0), dtype=np.float64),
            np.array((0.0, 0.0, 1.0), dtype=np.float64),
        )
        axis = max(
            candidates,
            key=lambda candidate: float(np.linalg.norm(np.cross(candidate, normal))),
        )
        u = axis - float(np.dot(axis, normal)) * normal
        u /= np.linalg.norm(u)
        v = np.cross(normal, u)
        uv = np.column_stack(
            (
                (points - points[0]) @ u,
                (points - points[0]) @ v,
            )
        )
        signs: set[int] = set()
        for index in range(len(uv)):
            previous = uv[index - 1]
            current = uv[index]
            following = uv[(index + 1) % len(uv)]
            cross = float(
                (current[0] - previous[0]) * (following[1] - current[1])
                - (current[1] - previous[1]) * (following[0] - current[0])
            )
            if abs(cross) > 1e-12:
                signs.add(1 if cross > 0.0 else -1)
        return len(signs) > 1


def _shell_is_cavity_or_concave(
        validated: ValidatedBlockSystem,
        shell_id: object,
) -> bool:
        candidate = validated.candidate_system
        shell = next(
            (
                item
                for item in candidate.shells
                if int(item.shell_id) == int(shell_id)
            ),
            None,
        )
        if shell is None:
            return False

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
        for face_use in shell.face_uses:
            face = faces.get(int(face_use.face_id))
            if face is None:
                continue
            if face.inner_loops:
                return True
            outer = _loop_coordinates(
                tuple(int(edge_id) for edge_id in face.outer_loop.edge_ids),
                face_use.orientation,
                edges,
                vertices,
            )
            if outer is not None and _polygon_is_concave(outer):
                return True
        return False


def _count_cavity_or_concave_blocks(validated: ValidatedBlockSystem) -> int:
        count = 0
        for block in validated.candidate_system.blocks:
            if block.cavity_shell_ids:
                count += 1
                continue
            if _shell_is_cavity_or_concave(
                validated,
                block.outer_shell_id,
            ):
                count += 1
        return count


def _boundary_role_metrics(
        validated: ValidatedBlockSystem,
) -> dict[str, PaperBoundaryRoleMetrics]:
        metrics = {
            "ORIGINAL_EXTERIOR": PaperBoundaryRoleMetrics(0, 0.0),
            "JOINT_INTERFACE": PaperBoundaryRoleMetrics(0, 0.0),
            "EXCAVATION_FREE_FACE": PaperBoundaryRoleMetrics(0, 0.0),
        }
        face_roles: dict[int, set[BoundaryRole]] = {}
        for interface in validated.interfaces:
            face_id = int(interface.face_id)
            face_roles.setdefault(face_id, set()).update(interface.boundary_roles)

        for face_id, roles in face_roles.items():
            area = _face_patch_area(validated, FaceId(face_id))
            if area is None:
                continue
            for role in roles:
                role_name = role.name
                if role_name not in metrics:
                    continue
                previous = metrics[role_name]
                metrics[role_name] = PaperBoundaryRoleMetrics(
                    face_count=previous.face_count + 1,
                    area_m2=previous.area_m2 + area,
                )
        return metrics


def _surface_area_m2(
        region: SurfaceRegion,
        length_unit: str,
) -> float:
        scale = {"m": 1.0, "cm": 0.01, "mm": 0.001}[length_unit]
        if isinstance(region, EllipseRegion):
            return float(
                math.pi
                * region.semi_major_m
                * region.semi_minor_m
                * scale
                * scale
            )
        if isinstance(region, PolygonRegion):
            outer = np.asarray(region.outer_loop_uv, dtype=np.float64)
            triangles = triangulate_polygon_with_holes_2d(
                outer,
                tuple(np.asarray(loop, dtype=np.float64) for loop in region.hole_loops_uv),
            )
            if triangles is None:
                outer_area = 0.5 * abs(
                    float(
                        np.sum(
                            outer[:, 0] * np.roll(outer[:, 1], -1)
                            - np.roll(outer[:, 0], -1) * outer[:, 1]
                        )
                    )
                )
                return float(outer_area * scale * scale)
            area = sum(
                0.5 * abs(
                    float(
                        (second[0] - first[0]) * (third[1] - first[1])
                        - (second[1] - first[1]) * (third[0] - first[0])
                    )
                )
                for first, second, third in triangles
            )
            return float(area * scale * scale)
        raise ValueError(f"Unsupported surface region: {type(region).__name__}")


def _source_fracture_area(
        source_model: SourceModel | None,
) -> float | None:
        if source_model is None:
            return None
        total = sum(
            _surface_area_m2(joint.region, source_model.length_unit)
            for joint in source_model.joints
        )
        return float(total)


def _source_model_volume_m3(source_model: SourceModel) -> float | None:
        scale = {"m": 1.0, "cm": 0.01, "mm": 0.001}[source_model.length_unit]
        triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        for boundary in source_model.solid.boundary_faces:
            region = boundary.region
            origin = np.asarray(region.frame.origin_xyz, dtype=np.float64) * scale
            basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
            outer_uv = np.asarray(region.outer_loop_uv, dtype=np.float64) * scale
            points = origin + outer_uv @ basis[:, :2].T
            face_triangles = _triangulate_polygon_3d([points[index] for index in range(len(points))])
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
        volume = abs(float(volume))
        return volume if math.isfinite(volume) and volume >= 0.0 else None


def _normalize_patch_role(role: FracturePatchRole | str) -> str:
        value = role.value if isinstance(role, FracturePatchRole) else str(role).strip()
        normalized = value.upper()
        if normalized in {"INTERNAL"}:
            return "INTERNAL"
        if normalized in {"SHARED_INTERFACE", "SHARED"}:
            return "SHARED"
        if normalized in {"EXPOSED", "BOUNDARY"}:
            return "BOUNDARY"
        return "OTHER"


def _fracture_balance(
        embedding: FractureEmbeddingResult | None,
        source_model: SourceModel | None,
        explicit_source_area_m2: float | Mapping[str, object] | None,
        length_unit: str,
) -> PaperFractureBalanceMetrics:
        patch_areas = {
            "INTERNAL": 0.0,
            "SHARED": 0.0,
            "BOUNDARY": 0.0,
        }
        if embedding is not None:
            shared_by_iface: dict[tuple[str, int], dict[int, float]] = {}
            for patch in embedding.patches:
                role = _normalize_patch_role(patch.role)
                if role == "OTHER":
                    continue
                area = _surface_area_m2(patch.region, length_unit)
                if role == "SHARED" and patch.interface_face_id is not None:
                    iface_key = (str(patch.source_joint_id), int(patch.interface_face_id))
                    by_block = shared_by_iface.setdefault(iface_key, {})
                    block_key = int(patch.block_id)
                    by_block[block_key] = by_block.get(block_key, 0.0) + area
                    continue
                patch_areas[role] += area
            for by_block in shared_by_iface.values():
                patch_areas["SHARED"] += float(sum(by_block.values()) / len(by_block))

        source_area: float | None
        if isinstance(explicit_source_area_m2, Mapping):
            source_area = float(
                sum(
                    _finite_nonnegative(str(key), value)
                    for key, value in explicit_source_area_m2.items()
                )
            )
        elif explicit_source_area_m2 is not None:
            source_area = _finite_nonnegative(
                "source_fracture_area_m2",
                explicit_source_area_m2,
            )
        else:
            source_area = _source_fracture_area(source_model)

        total_patch_area = float(sum(patch_areas.values()))
        preservation_rate = (
            None
            if source_area is None or source_area <= 0.0
            else total_patch_area / source_area
        )
        return PaperFractureBalanceMetrics(
            source_area_m2=source_area,
            patch_area_m2_by_role=MappingProxyType(dict(patch_areas)),
            patch_area_total_m2=total_patch_area,
            preservation_rate=preservation_rate,
        )


def _verification_gate_pass(
        verification_report: VerificationReport | Mapping[str, object] | str | Path | None,
) -> bool:
        if isinstance(verification_report, VerificationReport):
            return bool(verification_report.checks) and all(
                check.status == CheckStatus.PASS
                for check in verification_report.checks
            )
        if isinstance(verification_report, Path):
            if not verification_report.exists():
                return False
            try:
                payload = json.loads(verification_report.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return False
            return _verification_gate_pass(payload)
        if isinstance(verification_report, str):
            candidate = Path(verification_report)
            if candidate.exists():
                return _verification_gate_pass(candidate)
            normalized = verification_report.strip().upper()
            if normalized in {"PASS", "PASSED", "TRUE"}:
                return True
            if normalized in {"FAIL", "FAILED", "NOT_APPROVED", "FALSE"}:
                return False
            return False
        if isinstance(verification_report, Mapping):
            if "passed" in verification_report:
                value = verification_report["passed"]
                if isinstance(value, bool):
                    return value
                if str(value).strip().lower() in {"true", "pass", "passed"}:
                    return True
                if str(value).strip().lower() in {"false", "fail", "failed"}:
                    return False
            if "verification_gate_pass" in verification_report:
                value = verification_report["verification_gate_pass"]
                if isinstance(value, bool):
                    return value
            checks = verification_report.get("checks")
            if isinstance(checks, list) and checks:
                executed_statuses: list[str] = []
                for check in checks:
                    if not isinstance(check, Mapping):
                        return False
                    status = check.get("status")
                    if status is not None:
                        executed_statuses.append(str(status).strip().lower())
                    else:
                        executed_statuses.append("fail")
                return bool(executed_statuses) and all(
                    status == "pass"
                    for status in executed_statuses
                )
            status = verification_report.get("status") or verification_report.get("overall_status")
            if status is not None:
                return str(status).strip().upper() in {"PASS", "PASSED"}
        return False


def _resolve_verification_report(
        validated: ValidatedBlockSystem,
        verification_report: VerificationReport | Mapping[str, object] | str | Path | None,
        artifact_directory: Path | None,
) -> VerificationReport | Mapping[str, object] | str | Path | None:
        if verification_report is not None:
            return verification_report
        reference = validated.verification_report_ref
        candidates: list[Path] = []
        if reference:
            reference_path = Path(reference)
            candidates.append(reference_path)
            if artifact_directory is not None:
                candidates.append(artifact_directory / reference_path)
        if artifact_directory is not None:
            candidates.append(artifact_directory / "verification_report.json")
        for candidate in candidates:
            if candidate.exists():
                return candidate
        return None


def _lineage_distribution(
        lineage: Sequence[BlockLineageEntry | Mapping[str, object]],
) -> dict[str, int]:
        distribution = {
            "unchanged": 0,
            "modified": 0,
            "split": 0,
            "removed": 0,
        }
        for entry in lineage:
            if isinstance(entry, BlockLineageEntry):
                change_type = entry.change_type
            elif isinstance(entry, Mapping):
                change_type = str(entry.get("change_type", "")).strip().lower()
            else:
                continue
            if change_type in distribution:
                distribution[change_type] += 1
        return distribution


def _stage_durations(
        stage_durations_s: Mapping[str, object] | None,
) -> dict[str, float]:
        if stage_durations_s is None:
            return {}
        durations: dict[str, float] = {}
        for stage, value in stage_durations_s.items():
            name = str(stage).strip()
            if not name:
                continue
            durations[name] = _finite_nonnegative(
                f"stage_durations_s[{name}]",
                value,
            )
        return durations


def generate_paper_metrics(
        validated: ValidatedBlockSystem,
        *,
        embedding: FractureEmbeddingResult | None = None,
        lineage: Sequence[BlockLineageEntry | Mapping[str, object]] = (),
        verification_report: VerificationReport | Mapping[str, object] | str | Path | None = None,
        stage_durations_s: Mapping[str, object] | None = None,
        original_volume_m3: float | None = None,
        source_fracture_area_m2: float | Mapping[str, object] | None = None,
        source_model: SourceModel | None = None,
        backend: GeometryBackend | None = None,
        artifact_directory: Path | None = None,
        length_unit: str = "m",
) -> OperationResult[PaperBenchmarkMetrics]:
        """Generate paper-facing metrics without mutating P0-P4 domain objects."""
        if length_unit not in {"m", "cm", "mm"}:
            return _failed(
                "adapters.output.metrics",
                "INVALID_LENGTH_UNIT",
                f"Unsupported length unit: {length_unit}",
            )
        try:
            volumes_result = _block_volumes(validated, backend)
            if not volumes_result.is_success or volumes_result.value is None:
                return OperationResult.stop(
                    volumes_result.status,
                    diagnostics=volumes_result.diagnostics,
                )
            volumes = volumes_result.value
            if not volumes:
                minimum_volume: float | None = None
                maximum_volume: float | None = None
                mean_volume: float | None = None
            else:
                minimum_volume = float(min(volumes))
                maximum_volume = float(max(volumes))
                mean_volume = float(sum(volumes) / len(volumes))
            total_volume = float(sum(volumes))

            resolved_original_volume = original_volume_m3
            if resolved_original_volume is None and source_model is not None:
                resolved_original_volume = _source_model_volume_m3(source_model)
            if resolved_original_volume is not None:
                resolved_original_volume = _finite_nonnegative(
                    "original_volume_m3",
                    resolved_original_volume,
                )

            delta_v = (
                None
                if resolved_original_volume is None
                else total_volume - resolved_original_volume
            )
            relative_delta = (
                None
                if resolved_original_volume is None or resolved_original_volume <= 0.0
                else delta_v / resolved_original_volume
            )

            resolved_verification = _resolve_verification_report(
                validated,
                verification_report,
                artifact_directory,
            )
            gate_pass = _verification_gate_pass(resolved_verification)
            durations = _stage_durations(stage_durations_s)
            boundary_roles = _boundary_role_metrics(validated)
            fracture_balance = _fracture_balance(
                embedding,
                source_model,
                source_fracture_area_m2,
                length_unit,
            )
            lineage_distribution = _lineage_distribution(lineage)
            cavity_or_concave_count = _count_cavity_or_concave_blocks(validated)

            limitations: list[str] = []
            if resolved_original_volume is None:
                limitations.append(
                    "original_rock_volume_m3 was not provided; rock-volume conservation is unavailable"
                )
            if resolved_verification is None:
                limitations.append(
                    "verification_report was not provided; verification gate is NOT_APPROVED"
                )
            if embedding is None:
                limitations.append(
                    "FractureEmbeddingResult was not provided; fracture patch balance is unavailable"
                )

            metrics = PaperBenchmarkMetrics(
                block_count=len(volumes),
                block_volumes=PaperVolumeStatistics(
                    minimum_m3=minimum_volume,
                    maximum_m3=maximum_volume,
                    mean_m3=mean_volume,
                    total_m3=total_volume,
                ),
                original_rock_volume_m3=resolved_original_volume,
                rock_volume_conservation_delta_m3=delta_v,
                rock_volume_conservation_relative=relative_delta,
                cavity_or_concave_block_count=cavity_or_concave_count,
                boundary_roles=boundary_roles,
                fracture_balance=fracture_balance,
                lineage_distribution=lineage_distribution,
                verification_gate_pass=gate_pass,
                stage_durations_s=durations,
                metric_limitations=tuple(limitations),
            )
            return OperationResult.ok(metrics)
        except (TypeError, ValueError) as exc:
            return _failed(
                "adapters.output.metrics",
                "INVALID_METRICS_INPUT",
                str(exc),
            )


def _metrics_csv_rows(metrics: PaperBenchmarkMetrics) -> list[tuple[str, object, str]]:
        payload = metrics.to_dict()
        block_volume = payload["block_volume_statistics"]
        rock_conservation = payload["rock_volume_conservation"]
        fracture = payload["fracture_reembedding_area_balance"]
        rows: list[tuple[str, object, str]] = [
            ("block_count", metrics.block_count, "count"),
            ("block_volume_min_m3", block_volume["minimum_m3"], "m3"),
            ("block_volume_max_m3", block_volume["maximum_m3"], "m3"),
            ("block_volume_mean_m3", block_volume["mean_m3"], "m3"),
            ("block_volume_total_m3", block_volume["total_m3"], "m3"),
            (
                "original_rock_volume_m3",
                rock_conservation["original_rock_volume_m3"],
                "m3",
            ),
            ("delta_v_m3", rock_conservation["delta_v_m3"], "m3"),
            (
                "rock_volume_conservation_relative",
                rock_conservation["relative"],
                "dimensionless",
            ),
            (
                "cavity_or_concave_block_count",
                metrics.cavity_or_concave_block_count,
                "count",
            ),
        ]
        for role, values in metrics.boundary_roles.items():
            rows.append(
                (f"boundary_{role.lower()}_face_count", values.face_count, "count")
            )
            rows.append(
                (f"boundary_{role.lower()}_area_m2", values.area_m2, "m2")
            )

        rows.append(
            ("fracture_source_area_m2", fracture["source_area_m2"], "m2")
        )
        for role, area in fracture["patch_area_m2_by_role"].items():
            rows.append(
                (f"fracture_patch_{role.lower()}_area_m2", area, "m2")
            )
        rows.append(
            ("fracture_patch_area_total_m2", fracture["patch_area_total_m2"], "m2")
        )
        rows.append(
            ("fracture_preservation_rate", fracture["preservation_rate"], "dimensionless")
        )
        for change_type, count in metrics.lineage_distribution.items():
            rows.append(
                (f"lineage_{change_type}_count", count, "count")
            )
        rows.append(
            (
                "verification_gate_pass",
                "PASS" if metrics.verification_gate_pass else "NOT_APPROVED",
                "gate",
            )
        )
        for stage, duration in metrics.stage_durations_s.items():
            rows.append((f"stage_{stage}_duration_s", duration, "s"))
        return rows


def write_paper_metrics(
        metrics: PaperBenchmarkMetrics,
        destination_directory: Path,
        *,
        json_filename: str = "metrics.json",
        csv_filename: str = "metrics.csv",
) -> OperationResult[PaperMetricsExportManifest]:
        """Write paper benchmark metrics as JSON and flat CSV."""
        destination = Path(destination_directory)
        try:
            destination.mkdir(parents=True, exist_ok=True)
            if not destination.is_dir():
                raise ValueError(f"Destination is not a directory: {destination}")
            json_path = destination / json_filename
            csv_path = destination / csv_filename
            json_path.write_text(
                json.dumps(
                    metrics.to_dict(),
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                    allow_nan=False,
                )
                + "\n",
                encoding="utf-8",
            )
            with csv_path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("metric", "value", "unit"))
                for metric, value, unit in _metrics_csv_rows(metrics):
                    writer.writerow((metric, "" if value is None else value, unit))
            return OperationResult.ok(
                PaperMetricsExportManifest(
                    metrics_json=json_path,
                    metrics_csv=csv_path,
                    block_count=metrics.block_count,
                    verification_gate_pass=metrics.verification_gate_pass,
                )
            )
        except (OSError, TypeError, ValueError) as exc:
            return _failed(
                "adapters.output.metrics",
                "METRICS_WRITE_FAILED",
                f"Could not write paper metrics under {destination}: {exc}",
            )


def export_paper_metrics(
        validated: ValidatedBlockSystem,
        destination_directory: Path,
        *,
        embedding: FractureEmbeddingResult | None = None,
        lineage: Sequence[BlockLineageEntry | Mapping[str, object]] = (),
        verification_report: VerificationReport | Mapping[str, object] | str | Path | None = None,
        stage_durations_s: Mapping[str, object] | None = None,
        original_volume_m3: float | None = None,
        source_fracture_area_m2: float | Mapping[str, object] | None = None,
        source_model: SourceModel | None = None,
        backend: GeometryBackend | None = None,
        artifact_directory: Path | None = None,
        length_unit: str = "m",
        json_filename: str = "metrics.json",
        csv_filename: str = "metrics.csv",
) -> OperationResult[tuple[PaperBenchmarkMetrics, PaperMetricsExportManifest]]:
        generated = generate_paper_metrics(
            validated,
            embedding=embedding,
            lineage=lineage,
            verification_report=verification_report,
            stage_durations_s=stage_durations_s,
            original_volume_m3=original_volume_m3,
            source_fracture_area_m2=source_fracture_area_m2,
            source_model=source_model,
            backend=backend,
            artifact_directory=artifact_directory,
            length_unit=length_unit,
        )
        if not generated.is_success or generated.value is None:
            return OperationResult.stop(
                generated.status,
                diagnostics=generated.diagnostics,
            )
        exported = write_paper_metrics(
            generated.value,
            destination_directory,
            json_filename=json_filename,
            csv_filename=csv_filename,
        )
        if not exported.is_success or exported.value is None:
            return OperationResult.stop(
                exported.status,
                diagnostics=exported.diagnostics,
            )
        return OperationResult.ok((generated.value, exported.value))


class PaperMetricsExporter:
    """Convenience exporter for repeated paper-benchmark runs."""

    def export(
        self,
        validated: ValidatedBlockSystem,
        destination_directory: Path,
        **kwargs: object,
    ) -> OperationResult[tuple[PaperBenchmarkMetrics, PaperMetricsExportManifest]]:
        return export_paper_metrics(
            validated,
            destination_directory,
            **kwargs,
        )
