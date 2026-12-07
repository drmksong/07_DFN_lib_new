"""P0 coordinate-transform and scale robustness verification."""

from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from tests.fixtures.assertions import (
    REFERENCE_REGIONS,
    assert_adjacency_graph_equivalent,
    assert_approved_artifacts,
    assert_case,
    assert_partition_equivalent,
    block_adjacency_graph,
    face_polygons,
    polygon_area,
)
from tests.fixtures.builders import (
    permute_model,
    reference_case,
    system_config,
    transform_model,
)


def _rotation_x(angle_radians: float) -> np.ndarray:
    cosine = np.cos(angle_radians)
    sine = np.sin(angle_radians)
    return np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, cosine, -sine],
            [0.0, sine, cosine],
        ]
    )


def _rotation_z(angle_radians: float) -> np.ndarray:
    cosine = np.cos(angle_radians)
    sine = np.sin(angle_radians)
    return np.array(
        [
            [cosine, -sine, 0.0],
            [sine, cosine, 0.0],
            [0.0, 0.0, 1.0],
        ]
    )


_ROTATION = _rotation_x(np.deg2rad(20.0)) @ _rotation_z(np.deg2rad(30.0))


def _reference_graph(tmp_path: Path, case_id: str) -> dict[int, set[int]]:
    result = reconstruct(
        reference_case(case_id),
        system_config(),
        output_directory=tmp_path / f"reference-{case_id}",
    )
    return block_adjacency_graph(result)


def _joint_lengths_and_areas(result) -> tuple[list[float], list[float]]:
    system = result.validated_system.candidate_system
    network = system.arrangement.network
    xyz = {int(v.vertex_id): np.asarray(v.xyz) for v in network.vertices.vertices}
    used_edges = {
        int(edge_id)
        for face in system.arrangement.faces
        for edge_id in face.outer_loop.edge_ids
    }
    lengths = sorted(
        float(np.linalg.norm(xyz[int(e.end_vertex_id)] - xyz[int(e.start_vertex_id)]))
        for e in network.edges
        if int(e.edge_id) in used_edges
    )
    polygons = face_polygons(result)
    areas = sorted(
        polygon_area(polygons[int(iface.face_id)])
        for iface in result.validated_system.interfaces
        if BoundaryRole.JOINT_INTERFACE in iface.boundary_roles
    )
    return lengths, areas


@pytest.mark.system_verification
@pytest.mark.p0
def test_sv_r01_translation_preserves_partition(tmp_path: Path) -> None:
    translation = np.array([10.0, -20.0, 30.0])
    source = transform_model(
        reference_case("T02"),
        translation=tuple(translation),
    )
    config = system_config()
    output = tmp_path / "r01"

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=(0.5, 0.5),
        expected_interfaces=1,
        config=config,
    )
    assert_partition_equivalent(
        result,
        REFERENCE_REGIONS["T02"],
        transform_point=lambda p: p + translation,
        length_scale=50.0,
    )
    assert_adjacency_graph_equivalent(
        block_adjacency_graph(result), _reference_graph(tmp_path, "T02")
    )
    assert_approved_artifacts(result, output)


@pytest.mark.system_verification
@pytest.mark.extension
def test_sv_r02_large_translation_is_uncertain(tmp_path: Path) -> None:
    source = transform_model(
        reference_case("T02"),
        translation=(1.0e6, -1.0e6, 1.0e6),
    )
    output = tmp_path / "r02"

    result = reconstruct(
        source,
        system_config(),
        output_directory=output,
    )

    assert result.status == OperationStatus.UNCERTAIN
    assert result.validated_system is None
    assert any(
        diagnostic.code == "UNCERTAIN_COORDINATE_RANGE"
        for diagnostic in result.diagnostics
    )
    assert (output / "manifest.json").is_file()


@pytest.mark.system_verification
@pytest.mark.p0
def test_sv_r03_rotation_preserves_partition(tmp_path: Path) -> None:
    config = system_config()
    reference_graph = _reference_graph(tmp_path, "T05")
    base = reference_case("T05")
    for run_index, joint_order in enumerate(((0, 1), (1, 0))):
        source = transform_model(
            permute_model(base, joint_order=joint_order),
            rotation=_ROTATION,
        )
        output = tmp_path / f"r03-{run_index}"

        result = reconstruct(source, config, output_directory=output)

        assert_case(
            result,
            expected_volumes=(0.045, 0.275, 0.455, 0.225),
            expected_interfaces=4,
            config=config,
        )
        assert_partition_equivalent(
            result,
            REFERENCE_REGIONS["T05"],
            transform_point=lambda p: _ROTATION @ p,
        )
        assert_adjacency_graph_equivalent(
            block_adjacency_graph(result), reference_graph
        )
        assert_approved_artifacts(result, output)


@pytest.mark.system_verification
@pytest.mark.p0
def test_ut_geo_012_rotation_and_p0_coordinate_bound(tmp_path: Path) -> None:
    translation = np.array([9000.0, -9000.0, 0.0])
    source = transform_model(
        reference_case("T05"),
        rotation=_ROTATION,
        translation=tuple(translation),
    )
    config = system_config()
    output = tmp_path / "r03-coordinate-bound"

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=(0.045, 0.275, 0.455, 0.225),
        expected_interfaces=4,
        config=config,
        volume_atol=1e-9,
    )
    assert_partition_equivalent(
        result,
        REFERENCE_REGIONS["T05"],
        transform_point=lambda p: _ROTATION @ p + translation,
        length_scale=1.0e4,
        volume_rtol=1e-7,
    )
    assert_adjacency_graph_equivalent(
        block_adjacency_graph(result), _reference_graph(tmp_path, "T05")
    )
    assert_approved_artifacts(result, output)


@pytest.mark.system_verification
@pytest.mark.p0
@pytest.mark.parametrize("scale", (1.0e-3, 1.0, 1.0e3))
def test_sv_r04_scaled_tolerance_preserves_partition(
    tmp_path: Path,
    scale: float,
) -> None:
    source = transform_model(reference_case("T04"), scale=scale)
    config = system_config(scale)
    output = tmp_path / f"r04-{scale:g}"
    expected_volumes = tuple(0.125 * scale**3 for _ in range(8))

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=expected_volumes,
        expected_interfaces=12,
        config=config,
        volume_atol=1e-9 * scale**3,
    )
    assert_partition_equivalent(
        result,
        REFERENCE_REGIONS["T04"],
        transform_point=lambda p: scale * p,
        volume_scale=scale**3,
        length_scale=scale,
    )
    graph = block_adjacency_graph(result)
    assert all(len(neighbors) == 3 for neighbors in graph.values())
    assert_adjacency_graph_equivalent(graph, _reference_graph(tmp_path, "T04"))

    # Length ∝ s and interface area ∝ s².
    reference = reconstruct(
        reference_case("T04"),
        system_config(),
        output_directory=tmp_path / f"r04-unit-{scale:g}",
    )
    ref_lengths, ref_areas = _joint_lengths_and_areas(reference)
    lengths, areas = _joint_lengths_and_areas(result)
    np.testing.assert_allclose(lengths, np.array(ref_lengths) * scale, rtol=1e-9)
    np.testing.assert_allclose(areas, np.array(ref_areas) * scale**2, rtol=1e-9)
    assert_approved_artifacts(result, output)
