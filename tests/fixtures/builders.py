"""Independent source-model builders for P0 system verification."""

from dataclasses import replace

import numpy as np

from rockblocks.application.config import Capabilities, RunConfig, ToleranceConfig
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import (
    SourceBoundaryFace,
    SourceJoint,
    SourceModel,
    SourceSolid,
)
from rockblocks.domain.verification import VerificationProfile
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.repair.policy import RepairPolicy


P0_REQUIRED_CHECK_IDS = (
    "input.source_model",
    "geometry.incidence",
    "geometry.self_intersections",
    "topology.edge_reversals",
    "topology.shell_closure",
    "topology.vertex_neighborhoods",
    "block.volumes",
    "block.connectedness",
    "block.shell_orientation",
    "system.duplicate_blocks",
    "system.interior_overlaps",
    "system.coverage",
    "system.volume_balance",
    "system.interface_consistency",
)


def p0_config() -> RunConfig:
    return RunConfig(
        geometry_backend="python",
        requested_capabilities=Capabilities(
            analytic_discs=False,
            concave_polygons=False,
            coplanar_overlaps=False,
            multi_surface_vertices=False,
            multi_surface_edges=False,
            faces_with_holes=False,
            multiple_shells=False,
            nonmanifold_contacts=False,
            excavation=False,
        ),
        tolerances=ToleranceConfig(
            position_residual_m=1e-10,
            angle_rad=1e-10,
            degenerate_area_m2=1e-14,
            degenerate_volume_m3=1e-14,
            snap_limit_m=1e-6,
            volume_comparison_abs_m3=1e-10,
            volume_comparison_rel=1e-9,
        ),
        normalization_policy=NormalizationPolicy(
            policy_id="p0-input-preservation",
            allow_coordinate_changes=False,
            allow_vertex_snapping=False,
            allow_coplanar_consolidation=False,
            require_source_compatibility=True,
        ),
        repair_policy=RepairPolicy(
            policy_id="p0-repair-disabled",
            enabled=False,
            maximum_attempts=0,
            maximum_displacement_m=0.0,
            allowed_operation_codes=(),
        ),
        verification_profile=VerificationProfile(
            profile_id="p0",
            required_check_ids=(
                "geometry.incidence",
                "topology.shell_closure",
                "system.coverage",
            ),
            maximum_reference_cells=1000,
        ),
        save_checkpoints=True,
        maximum_trace_steps=100000,
    )


def system_config(scale: float = 1.0) -> RunConfig:
    base = p0_config()
    tolerances = ToleranceConfig(
        position_residual_m=1e-10 * scale,
        angle_rad=base.tolerances.angle_rad,
        degenerate_area_m2=1e-14 * scale**2,
        degenerate_volume_m3=1e-14 * scale**3,
        snap_limit_m=1e-6 * scale,
        volume_comparison_abs_m3=1e-10 * scale**3,
        volume_comparison_rel=base.tolerances.volume_comparison_rel,
    )
    return replace(
        base,
        tolerances=tolerances,
        verification_profile=VerificationProfile(
            profile_id="p0-system",
            required_check_ids=P0_REQUIRED_CHECK_IDS,
            maximum_reference_cells=1000,
        ),
        save_checkpoints=True,
    )


def _region(
    origin: tuple[float, float, float],
    basis: tuple[tuple[float, float, float], ...],
    u_limits: tuple[float, float],
    v_limits: tuple[float, float],
) -> PolygonRegion:
    u0, u1 = u_limits
    v0, v1 = v_limits
    return PolygonRegion(
        frame=LocalFrame(
            origin_xyz=np.array(origin, dtype=float),
            basis_xyz=np.array(basis, dtype=float),
        ),
        outer_loop_uv=np.array(
            [
                [u0, v0],
                [u1, v0],
                [u1, v1],
                [u0, v1],
            ],
            dtype=float,
        ),
    )


def cube_boundaries() -> tuple[SourceBoundaryFace, ...]:
    face_specs = (
        (
            (0.0, 0.0, 0.0),
            ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)),
        ),
        (
            (1.0, 0.0, 0.0),
            ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        ),
        (
            (0.0, 0.0, 0.0),
            ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
        ),
        (
            (0.0, 1.0, 1.0),
            ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),
        ),
        (
            (0.0, 1.0, 0.0),
            ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0)),
        ),
        (
            (0.0, 0.0, 1.0),
            ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        ),
    )
    faces = tuple(
        SourceBoundaryFace(
            source_id=SourceId(f"boundary-{index}"),
            region=_region(origin, basis, (0.0, 1.0), (0.0, 1.0)),
        )
        for index, (origin, basis) in enumerate(face_specs)
    )
    cube_center = np.array([0.5, 0.5, 0.5])
    for face in faces:
        region = face.region
        assert isinstance(region, PolygonRegion)
        basis = region.frame.basis_xyz
        assert abs(float(np.linalg.det(basis)) - 1.0) <= 1e-12
        points = (
            region.outer_loop_uv @ basis[:, :2].T + region.frame.origin_xyz
        )
        assert np.all(points >= -1e-12) and np.all(points <= 1.0 + 1e-12)
        centroid = np.mean(points, axis=0)
        assert float(np.dot(basis[:, 2], centroid - cube_center)) > 0.0
        # The CCW local loop must produce a 3D loop normal equal to basis[:, 2].
        loop_normal = np.zeros(3)
        for index in range(len(points)):
            loop_normal += np.cross(points[index], points[(index + 1) % len(points)])
        assert float(np.dot(loop_normal, basis[:, 2])) > 0.0
    # Divergence-theorem self-check: the six outward faces enclose volume 1.
    volume = 0.0
    for face in faces:
        region = face.region
        points = region.outer_loop_uv @ region.frame.basis_xyz[:, :2].T + region.frame.origin_xyz
        for index in range(1, len(points) - 1):
            volume += float(
                np.dot(points[0], np.cross(points[index], points[index + 1]))
            ) / 6.0
    assert abs(volume - 1.0) <= 1e-12
    return faces


def x_joint(
    source_id: str,
    coordinate: float,
    *,
    y_limits: tuple[float, float] = (-0.25, 1.25),
    z_limits: tuple[float, float] = (-0.25, 1.25),
) -> SourceJoint:
    y0, y1 = y_limits
    z0, z1 = z_limits
    return SourceJoint(
        source_id=SourceId(source_id),
        region=_region(
            (coordinate, y0, z0),
            ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            (0.0, y1 - y0),
            (0.0, z1 - z0),
        ),
    )


def y_joint(
    source_id: str,
    coordinate: float,
    *,
    x_limits: tuple[float, float] = (-0.25, 1.25),
    z_limits: tuple[float, float] = (-0.25, 1.25),
) -> SourceJoint:
    x0, x1 = x_limits
    z0, z1 = z_limits
    return SourceJoint(
        source_id=SourceId(source_id),
        region=_region(
            (x0, coordinate, z0),
            ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
            (0.0, x1 - x0),
            (0.0, z1 - z0),
        ),
    )


def z_joint(
    source_id: str,
    coordinate: float,
    *,
    x_limits: tuple[float, float] = (-0.25, 1.25),
    y_limits: tuple[float, float] = (-0.25, 1.25),
) -> SourceJoint:
    x0, x1 = x_limits
    y0, y1 = y_limits
    return SourceJoint(
        source_id=SourceId(source_id),
        region=_region(
            (x0, y0, coordinate),
            ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            (0.0, x1 - x0),
            (0.0, y1 - y0),
        ),
    )


def oblique_joint() -> SourceJoint:
    length = np.sqrt(1.6**2 + 1.6**2)
    u = (1.0 / np.sqrt(2.0), -1.0 / np.sqrt(2.0), 0.0)
    v = (0.0, 0.0, 1.0)
    normal = np.cross(u, v)
    basis = np.column_stack((u, v, normal)).tolist()
    return SourceJoint(
        source_id=SourceId("joint-oblique"),
        region=_region(
            (-0.4, 1.2, -0.25),
            basis,
            (0.0, float(length)),
            (0.0, 1.5),
        ),
    )


def reference_model(joints: tuple[SourceJoint, ...] = ()) -> SourceModel:
    return SourceModel(
        solid=SourceSolid(boundary_faces=cube_boundaries()),
        joints=joints,
        length_unit="m",
        metadata={"fixture": "P0-unit-cube"},
    )


def reference_case(case_id: str) -> SourceModel:
    if case_id == "T00":
        return reference_model()
    if case_id == "T01":
        return reference_model(
            (
                x_joint(
                    "joint-internal-x",
                    0.5,
                    y_limits=(0.25, 0.75),
                    z_limits=(0.25, 0.75),
                ),
            )
        )
    if case_id == "T02":
        return reference_model((x_joint("joint-full-x", 0.5),))
    if case_id == "T03":
        return reference_model(
            (
                x_joint(
                    "joint-internal-x",
                    0.5,
                    y_limits=(0.25, 0.75),
                    z_limits=(0.25, 0.75),
                ),
                y_joint(
                    "joint-internal-y",
                    0.5,
                    x_limits=(0.25, 0.75),
                    z_limits=(0.25, 0.75),
                ),
            )
        )
    if case_id == "T04":
        return reference_model(
            (
                x_joint("joint-full-x", 0.5),
                y_joint("joint-full-y", 0.5),
                z_joint("joint-full-z", 0.5),
            )
        )
    if case_id == "T05":
        return reference_model(
            (
                x_joint("joint-full-x", 0.5),
                oblique_joint(),
            )
        )
    if case_id == "T06":
        return reference_model(
            (
                x_joint("joint-thin-a", 0.5),
                x_joint("joint-thin-b", 0.500001),
            )
        )
    raise ValueError(f"Unknown P0 reference case: {case_id}")


def transform_model(
    model: SourceModel,
    *,
    scale: float = 1.0,
    rotation: np.ndarray | None = None,
    translation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> SourceModel:
    rotation_matrix = np.eye(3) if rotation is None else np.asarray(rotation)
    offset = np.array(translation, dtype=float)

    def transform_region(region: PolygonRegion) -> PolygonRegion:
        return PolygonRegion(
            frame=LocalFrame(
                origin_xyz=scale * (rotation_matrix @ region.frame.origin_xyz) + offset,
                basis_xyz=rotation_matrix @ region.frame.basis_xyz,
            ),
            outer_loop_uv=region.outer_loop_uv * scale,
        )

    return SourceModel(
        solid=SourceSolid(
            boundary_faces=tuple(
                SourceBoundaryFace(
                    source_id=face.source_id,
                    region=transform_region(face.region),
                )
                for face in model.solid.boundary_faces
            )
        ),
        joints=tuple(
            SourceJoint(
                source_id=joint.source_id,
                region=transform_region(joint.region),
                property_ref=joint.property_ref,
            )
            for joint in model.joints
        ),
        length_unit=model.length_unit,
        metadata=dict(model.metadata),
    )


def permute_model(
    model: SourceModel,
    *,
    boundary_order: tuple[int, ...] | None = None,
    joint_order: tuple[int, ...] | None = None,
) -> SourceModel:
    boundary_order = boundary_order or tuple(
        range(len(model.solid.boundary_faces))
    )
    joint_order = joint_order or tuple(range(len(model.joints)))
    return replace(
        model,
        solid=SourceSolid(
            tuple(model.solid.boundary_faces[index] for index in boundary_order)
        ),
        joints=tuple(model.joints[index] for index in joint_order),
    )


def rotate_polygon_starts(
    model: SourceModel,
    offset: int = 1,
) -> SourceModel:
    def region_with_rotated_start(region: PolygonRegion) -> PolygonRegion:
        return replace(
            region,
            outer_loop_uv=np.roll(region.outer_loop_uv, -offset, axis=0),
        )

    return replace(
        model,
        solid=SourceSolid(
            tuple(
                replace(
                    face,
                    region=region_with_rotated_start(face.region),
                )
                for face in model.solid.boundary_faces
            )
        ),
        joints=tuple(
            replace(
                joint,
                region=region_with_rotated_start(joint.region),
            )
            for joint in model.joints
        ),
    )


def reverse_region_orientation(region: PolygonRegion) -> PolygonRegion:
    basis = np.asarray(region.frame.basis_xyz)
    reversed_basis = np.column_stack(
        (-basis[:, 0], basis[:, 1], -basis[:, 2])
    )
    local_points = np.asarray(region.outer_loop_uv)
    reversed_local_points = np.flip(
        np.column_stack((-local_points[:, 0], local_points[:, 1])),
        axis=0,
    )
    return PolygonRegion(
        frame=LocalFrame(
            origin_xyz=region.frame.origin_xyz,
            basis_xyz=reversed_basis,
        ),
        outer_loop_uv=reversed_local_points,
        hole_loops_uv=tuple(
            np.flip(
                np.column_stack((-loop[:, 0], loop[:, 1])),
                axis=0,
            )
            for loop in region.hole_loops_uv
        ),
        geometry_ref=region.geometry_ref,
    )


def reverse_model_orientation(model: SourceModel) -> SourceModel:
    return replace(
        model,
        solid=SourceSolid(
            tuple(
                replace(
                    face,
                    region=reverse_region_orientation(face.region),
                )
                for face in model.solid.boundary_faces
            )
        ),
        joints=tuple(
            replace(
                joint,
                region=reverse_region_orientation(joint.region),
            )
            for joint in model.joints
        ),
    )


def reverse_joint_orientations(
    model: SourceModel,
    joint_indices: tuple[int, ...] = (0,),
) -> SourceModel:
    """Reverse the orientation of a subset of joints only (SV-I03 partial)."""
    selected = set(joint_indices)
    return replace(
        model,
        joints=tuple(
            replace(joint, region=reverse_region_orientation(joint.region))
            if index in selected
            else joint
            for index, joint in enumerate(model.joints)
        ),
    )


def rename_source_ids(model: SourceModel) -> SourceModel:
    return replace(
        model,
        solid=SourceSolid(
            tuple(
                replace(
                    face,
                    source_id=SourceId(
                        f"renamed-boundary-{len(model.solid.boundary_faces) - index}"
                    ),
                )
                for index, face in enumerate(model.solid.boundary_faces)
            )
        ),
        joints=tuple(
            replace(
                joint,
                source_id=SourceId(
                    f"renamed-joint-{len(model.joints) - index}"
                ),
            )
            for index, joint in enumerate(model.joints)
        ),
    )
