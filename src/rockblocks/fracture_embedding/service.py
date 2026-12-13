"""Post-reconstruction fracture embedding service."""

import json
import math

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import (
    EmbeddedFracturePatch,
    FractureEmbeddingResult,
)
from rockblocks.domain.enums import (
    BoundaryRole,
    FracturePatchRole,
    OperationStatus,
    Severity,
)
from rockblocks.domain.geometry import EllipseRegion, LocalFrame, PolygonRegion
from rockblocks.domain.ids import FaceId, SourceId, SurfaceId
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.fracture_embedding.clipping import (
    BlockFaceMesh,
    block_face_meshes,
    clip_surface_to_face_triangles,
)
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.spatial_index import SpatialIndex
from rockblocks.observability.reporting import write_embedding_summary


_UNIT_SCALES = {
    "m": 1.0,
    "mm": 1e-3,
    "cm": 1e-2,
}


def _to_working_region(
    region: PolygonRegion,
    *,
    unit_scale: float,
    origin_shift_xyz: tuple[float, float, float] | None,
) -> PolygonRegion:
    origin = np.asarray(region.frame.origin_xyz, dtype=np.float64) * unit_scale
    if origin_shift_xyz is not None:
        origin -= np.asarray(origin_shift_xyz, dtype=np.float64)
    return PolygonRegion(
        frame=LocalFrame(
            origin_xyz=origin,
            basis_xyz=region.frame.basis_xyz,
        ),
        outer_loop_uv=region.outer_loop_uv * unit_scale,
        hole_loops_uv=tuple(
            loop * unit_scale for loop in region.hole_loops_uv
        ),
        geometry_ref=region.geometry_ref,
    )


def _region_area(region: PolygonRegion) -> float:
    def loop_area(loop: np.ndarray) -> float:
        return abs(
            0.5
            * float(
                np.sum(
                    loop[:, 0] * np.roll(loop[:, 1], -1)
                    - np.roll(loop[:, 0], -1) * loop[:, 1]
                )
            )
        )

    return loop_area(region.outer_loop_uv) - sum(
        loop_area(loop) for loop in region.hole_loops_uv
    )


def _clip_area_tolerance(
    first_area: float,
    second_area: float,
    position_tolerance: float,
    area_tolerance: float,
) -> float:
    scale = math.sqrt(max(first_area, second_area, area_tolerance))
    return max(area_tolerance, 10.0 * position_tolerance * scale)


def _shape_history(region: PolygonRegion) -> dict[str, object]:
    geometry_ref = (
        str(region.geometry_ref) if region.geometry_ref is not None else None
    )
    if geometry_ref is not None and geometry_ref.startswith("shape-history:"):
        encoded = geometry_ref.removeprefix("shape-history:")
        try:
            history = json.loads(encoded)
        except json.JSONDecodeError:
            history = None
        if isinstance(history, dict):
            return {str(key): value for key, value in history.items()}
    result: dict[str, object] = {"shape": "polygon"}
    if geometry_ref is not None:
        result["geometry_ref"] = geometry_ref
    return result


def _canonical_loop_xyz(
    region: PolygonRegion,
    loop_uv: np.ndarray,
) -> tuple[tuple[float, float, float], ...]:
    points = (
        loop_uv @ region.frame.basis_xyz[:, :2].T
        + region.frame.origin_xyz
    )
    if len(points) > 1 and np.array_equal(points[0], points[-1]):
        points = points[:-1]
    sequence = tuple(
        tuple(float(component) for component in point)
        for point in points
    )
    reversed_sequence = tuple(reversed(sequence))
    rotations = [
        sequence[index:] + sequence[:index]
        for index in range(len(sequence))
    ]
    rotations.extend(
        reversed_sequence[index:] + reversed_sequence[:index]
        for index in range(len(reversed_sequence))
    )
    return min(rotations)


def _patch_geometry_signature(
    region: PolygonRegion,
) -> tuple[
    tuple[tuple[float, float, float], ...],
    tuple[tuple[tuple[float, float, float], ...], ...],
]:
    return (
        _canonical_loop_xyz(region, region.outer_loop_uv),
        tuple(
            sorted(
                _canonical_loop_xyz(region, hole)
                for hole in region.hole_loops_uv
            )
        ),
    )


def _unique_patch_area(
    patches: tuple[EmbeddedFracturePatch, ...],
    area_tolerance: float,
    position_tolerance: float = 0.0,
) -> tuple[float, str | None]:
    shared_groups: dict[
        tuple[SourceId, FaceId],
        dict[int, list[EmbeddedFracturePatch]],
    ] = {}
    selected: list[EmbeddedFracturePatch] = []
    for patch in patches:
        if patch.role != FracturePatchRole.SHARED_INTERFACE:
            selected.append(patch)
            continue
        if patch.interface_face_id is None:
            return 0.0, (
                "A SHARED_INTERFACE patch is missing its interface_face_id"
            )
        group = shared_groups.setdefault(
            (patch.source_joint_id, patch.interface_face_id),
            {},
        )
        group.setdefault(int(patch.block_id), []).append(patch)

    for block_groups in shared_groups.values():
        if len(block_groups) != 2:
            return 0.0, (
                "A SHARED_INTERFACE patch is not present on exactly two blocks"
            )
        side_areas = [
            math.fsum(
                _region_area(patch.region)
                for patch in block_patches
                if isinstance(patch.region, PolygonRegion)
            )
            for block_patches in block_groups.values()
        ]
        side_area_tolerance = _clip_area_tolerance(
            side_areas[0],
            side_areas[1],
            position_tolerance,
            area_tolerance,
        )
        if abs(side_areas[0] - side_areas[1]) > side_area_tolerance:
            return 0.0, (
                "Shared-interface patch areas differ between adjacent blocks"
            )
        selected.extend(block_groups[min(block_groups)])

    seen: set[
        tuple[
            SourceId,
            tuple[
                tuple[tuple[float, float, float], ...],
                tuple[tuple[tuple[float, float, float], ...], ...],
            ],
        ]
    ] = set()
    unique_area = 0.0
    for patch in selected:
        if not isinstance(patch.region, PolygonRegion):
            return 0.0, "An embedded patch has a non-polygon region"
        signature = (
            patch.source_joint_id,
            _patch_geometry_signature(patch.region),
        )
        if signature in seen:
            continue
        seen.add(signature)
        unique_area += _region_area(patch.region)
    return unique_area, None


def _build_embedding_summary(
    source: SourceModel,
    regions_by_source: dict[SourceId, PolygonRegion],
    patches: tuple[EmbeddedFracturePatch, ...],
    *,
    run_id: str,
    model_revision: str,
    area_tolerance: float,
    position_tolerance: float = 0.0,
) -> tuple[dict[str, object], tuple[Diagnostic, ...]]:
    patch_groups: dict[SourceId, list[EmbeddedFracturePatch]] = {}
    for patch in patches:
        patch_groups.setdefault(patch.source_joint_id, []).append(patch)

    joint_rows: list[dict[str, object]] = []
    diagnostics: list[Diagnostic] = []
    totals = {
        "source_joint_area_m2": 0.0,
        "unique_embedded_area_m2": 0.0,
        "block_patch_area_sum_m2": 0.0,
        "exterior_excluded_area_m2": 0.0,
        "area_balance_residual_m2": 0.0,
    }

    for joint in source.joints:
        joint_patches = tuple(patch_groups.get(joint.source_id, ()))
        region = regions_by_source[joint.source_id]
        source_area = _region_area(region)
        block_area = math.fsum(
            _region_area(patch.region)
            for patch in joint_patches
            if isinstance(patch.region, PolygonRegion)
        )
        unique_area, unique_error = _unique_patch_area(
            joint_patches,
            area_tolerance,
            position_tolerance,
        )
        exterior_area = max(0.0, source_area - unique_area)
        residual = source_area - unique_area - exterior_area
        balance_passed = (
            unique_error is None
            and math.isfinite(source_area)
            and math.isfinite(block_area)
            and math.isfinite(unique_area)
            and source_area >= 0.0
            and block_area >= 0.0
            and unique_area >= 0.0
            and abs(residual) <= area_tolerance
        )
        if not balance_passed:
            message = unique_error or (
                "Embedded patch area does not balance against the source joint area"
            )
            diagnostics.append(
                Diagnostic(
                    code="AREA_BALANCE_FAILED",
                    severity=Severity.ERROR,
                    stage="fracture_embedding.area_balance",
                    message=message,
                    source_ids=(joint.source_id,),
                )
            )

        metrics = {
            "source_joint_area_m2": source_area,
            "unique_embedded_area_m2": unique_area,
            "block_patch_area_sum_m2": block_area,
            "exterior_excluded_area_m2": exterior_area,
            "area_balance_residual_m2": residual,
        }
        row: dict[str, object] = {
            "source_joint_id": str(joint.source_id),
            "shape_history": _shape_history(region),
            **metrics,
            "area_balance_passed": balance_passed,
        }
        joint_rows.append(row)
        for key, value in metrics.items():
            totals[key] += value

    totals_passed = (
        all(math.isfinite(value) for value in totals.values())
        and abs(totals["area_balance_residual_m2"]) <= area_tolerance
        and all(bool(row["area_balance_passed"]) for row in joint_rows)
    )
    if not totals_passed and not diagnostics:
        diagnostics.append(
            Diagnostic(
                code="AREA_BALANCE_FAILED",
                severity=Severity.ERROR,
                stage="fracture_embedding.area_balance",
                message="Total embedded fracture area does not balance",
                source_ids=tuple(joint.source_id for joint in source.joints),
            )
        )
    payload: dict[str, object] = {
        "run_id": run_id,
        "model_revision": model_revision,
        "length_unit": "m",
        "source_length_unit": source.length_unit,
        "area_tolerance_m2": area_tolerance,
        "exterior_excluded_area_method": "source_minus_unique_embedded",
        "source_metadata": dict(source.metadata),
        "joints": joint_rows,
        "totals": totals,
        "area_balance_passed": totals_passed,
    }
    return payload, tuple(diagnostics)


class FractureEmbeddingService:
    """Fracture embedding service contract."""

    def __init__(
        self,
        backend: GeometryBackend,
        spatial_index: SpatialIndex,
    ) -> None:
        self.backend = backend
        self.spatial_index = spatial_index

    def embed(
        self,
        source: SourceModel,
        working: WorkingModel,
        validated: ValidatedBlockSystem,
        context: RunContext,
    ) -> OperationResult[FractureEmbeddingResult]:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="fracture_embedding.service",
                        message="Fracture embedding cancelled",
                    ),
                ),
            )
        if source is None or working is None or validated is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_CONFIGURATION",
                        severity=Severity.ERROR,
                        stage="fracture_embedding.service",
                        message=(
                            "source, working, and validated inputs must not be None"
                        ),
                    ),
                ),
            )
        if working.model_revision != validated.candidate_system.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="fracture_embedding.service",
                        message="Working model and validated system revisions differ",
                    ),
                ),
            )
        if not self.backend.capabilities.fracture_embedding:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="fracture_embedding.service",
                        message="Fracture embedding capability is disabled",
                    ),
                ),
            )

        unit_scale = _UNIT_SCALES[source.length_unit]
        position_tolerance = context.config.tolerances.position_residual_m
        area_tolerance = context.config.tolerances.degenerate_area_m2
        interfaces = {
            interface.face_id: interface
            for interface in validated.interfaces
        }
        source_regions_by_source: dict[SourceId, PolygonRegion] = {}
        patches: list[EmbeddedFracturePatch] = []
        contact_refs: list[str] = []

        for joint_index, joint in enumerate(source.joints):
            if isinstance(joint.region, EllipseRegion):
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="fracture_embedding.service",
                            message=(
                                "EllipseRegion is unsupported for fracture embedding; "
                                "convert it to a PolygonRegion first"
                            ),
                            source_ids=(joint.source_id,),
                        ),
                    ),
                )

            region = _to_working_region(
                joint.region,
                unit_scale=unit_scale,
                origin_shift_xyz=working.origin_shift_xyz,
            )
            source_regions_by_source[joint.source_id] = region

            candidate_surface = CuttingSurface(
                surface_id=SurfaceId(joint_index),
                region=region,
                source=SourceReference(source_ids=(joint.source_id,)),
                boundary_roles=frozenset(),
            )
            block_ids = self.spatial_index.candidate_blocks_for_surface(
                candidate_surface,
                validated.candidate_system,
                expansion_m=position_tolerance,
            )
            for block_id in block_ids:
                block = next(
                    (
                        item
                        for item in validated.candidate_system.blocks
                        if item.block_id == block_id
                    ),
                    None,
                )
                if block is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="fracture_embedding.service",
                                message="Spatial index returned an unknown block ID",
                                source_ids=(joint.source_id,),
                            ),
                        ),
                    )

                clipped = self.backend.clip_surface_to_block(
                    region,
                    block,
                    validated.candidate_system,
                )
                if not clipped.is_success or clipped.value is None:
                    return OperationResult.stop(
                        clipped.status,
                        diagnostics=clipped.diagnostics,
                    )

                face_mesh_result = block_face_meshes(
                    block,
                    validated.candidate_system,
                    faces_with_holes=self.backend.capabilities.faces_with_holes,
                )
                if not face_mesh_result.is_success or face_mesh_result.value is None:
                    return OperationResult.stop(
                        face_mesh_result.status,
                        diagnostics=face_mesh_result.diagnostics,
                    )

                boundary_faces: list[
                    tuple[BlockFaceMesh, FracturePatchRole, FaceId | None]
                ] = []
                for face_mesh in face_mesh_result.value:
                    interface = interfaces.get(face_mesh.face_id)
                    if interface is None:
                        continue
                    if not any(
                        side.block_id == block.block_id
                        for side in (interface.side_a, interface.side_b)
                    ):
                        continue
                    is_original_exterior = (
                        BoundaryRole.ORIGINAL_EXTERIOR in interface.boundary_roles
                    )
                    is_joint_interface = (
                        BoundaryRole.JOINT_INTERFACE in interface.boundary_roles
                    )
                    is_excavation_free = (
                        BoundaryRole.EXCAVATION_FREE_FACE
                        in interface.boundary_roles
                    )
                    role_count = sum(
                        (
                            is_original_exterior,
                            is_joint_interface,
                            is_excavation_free,
                        )
                    )
                    if role_count > 1:
                        return OperationResult.stop(
                            OperationStatus.UNCERTAIN,
                            diagnostics=(
                                Diagnostic(
                                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                    severity=Severity.WARNING,
                                    stage="fracture_embedding.service",
                                    message=(
                                        "A block face has conflicting exterior and "
                                        "joint-interface or excavation-free roles"
                                    ),
                                    source_ids=(joint.source_id,),
                                ),
                            ),
                        )
                    if is_original_exterior or is_excavation_free:
                        role = FracturePatchRole.EXPOSED
                        interface_face_id = None
                    elif is_joint_interface:
                        role = FracturePatchRole.SHARED_INTERFACE
                        interface_face_id = face_mesh.face_id
                    else:
                        continue

                    boundary_faces.append(
                        (face_mesh, role, interface_face_id)
                    )

                patch_regions: list[
                    tuple[PolygonRegion, FracturePatchRole, FaceId | None]
                ] = []
                for area_region in clipped.value.area_regions:
                    boundary_patches: list[
                        tuple[PolygonRegion, FracturePatchRole, FaceId | None]
                    ] = []
                    for face_mesh, role, interface_face_id in boundary_faces:
                        face_clip = clip_surface_to_face_triangles(
                            area_region,
                            face_mesh.triangles_xyz,
                            position_tolerance=position_tolerance,
                            area_tolerance=area_tolerance,
                        )
                        if not face_clip.is_success or face_clip.value is None:
                            return OperationResult.stop(
                                face_clip.status,
                                diagnostics=face_clip.diagnostics,
                            )
                        boundary_patches.extend(
                            (patch_region, role, interface_face_id)
                            for patch_region in face_clip.value.area_regions
                        )

                    if not boundary_patches:
                        patch_regions.append(
                            (area_region, FracturePatchRole.INTERNAL, None)
                        )
                        continue

                    block_area = _region_area(area_region)
                    boundary_area = sum(
                        _region_area(patch_region)
                        for patch_region, _, _ in boundary_patches
                    )
                    if abs(block_area - boundary_area) > _clip_area_tolerance(
                        block_area,
                        boundary_area,
                        position_tolerance,
                        area_tolerance,
                    ):
                        return OperationResult.stop(
                            OperationStatus.UNCERTAIN,
                            diagnostics=(
                                Diagnostic(
                                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                    severity=Severity.WARNING,
                                    stage="fracture_embedding.service",
                                    message=(
                                        "A block-clipped fracture region is only "
                                        "partially covered by a coplanar interface"
                                    ),
                                    source_ids=(joint.source_id,),
                                ),
                            ),
                        )
                    patch_regions.extend(boundary_patches)

                covered_interface_ids = {
                    interface_face_id
                    for _, role, interface_face_id in patch_regions
                    if role == FracturePatchRole.SHARED_INTERFACE
                    and interface_face_id is not None
                }
                for face_mesh, role, interface_face_id in boundary_faces:
                    if (
                        role != FracturePatchRole.SHARED_INTERFACE
                        or interface_face_id is None
                        or interface_face_id in covered_interface_ids
                    ):
                        continue
                    face_clip = clip_surface_to_face_triangles(
                        region,
                        face_mesh.triangles_xyz,
                        position_tolerance=position_tolerance,
                        area_tolerance=area_tolerance,
                    )
                    if not face_clip.is_success or face_clip.value is None:
                        return OperationResult.stop(
                            face_clip.status,
                            diagnostics=face_clip.diagnostics,
                        )
                    for patch_region in face_clip.value.area_regions:
                        patch_regions.append(
                            (patch_region, role, interface_face_id)
                        )

                for patch_index, (
                    patch_region,
                    role,
                    interface_face_id,
                ) in enumerate(patch_regions):
                    patches.append(
                        EmbeddedFracturePatch(
                            patch_ref=(
                                f"{joint.source_id}:{int(block.block_id)}:"
                                f"{patch_index}"
                            ),
                            block_id=block.block_id,
                            source_joint_id=joint.source_id,
                            region=patch_region,
                            role=role,
                            interface_face_id=interface_face_id,
                        )
                    )

                contact_refs.extend(
                    f"{joint.source_id}:{int(block.block_id)}:line:{index}"
                    for index, _ in enumerate(clipped.value.line_contacts_xyz)
                )
                contact_refs.extend(
                    f"{joint.source_id}:{int(block.block_id)}:point:{index}"
                    for index, _ in enumerate(clipped.value.point_contacts_xyz)
                )

        patch_tuple = tuple(patches)
        summary_payload, balance_diagnostics = _build_embedding_summary(
            source,
            source_regions_by_source,
            patch_tuple,
            run_id=context.run_id,
            model_revision=working.model_revision,
            area_tolerance=area_tolerance,
            position_tolerance=position_tolerance,
        )
        summary_ref = write_embedding_summary(summary_payload, context)
        if balance_diagnostics:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=balance_diagnostics,
                artifact_refs=(summary_ref,),
            )
        return OperationResult.ok(
            FractureEmbeddingResult(
                model_revision=working.model_revision,
                patches=patch_tuple,
                lower_dimensional_contact_refs=tuple(contact_refs),
            ),
            artifact_refs=(summary_ref,),
        )
