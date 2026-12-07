"""Authoritative P0 reference-case verification through the public API."""

from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import BoundaryRole
from rockblocks.domain.source import SourceModel
from tests.fixtures.assertions import (
    REFERENCE_REGIONS,
    assert_approved_artifacts,
    assert_case,
    assert_partition_equivalent,
    block_adjacency_graph,
    face_polygons,
    polygon_area,
    polygon_area_vector,
)
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.p0]


EXPECTED_CASES = (
    ("T00", (1.0,), 0),
    ("T01", (1.0,), 0),
    ("T02", (0.5, 0.5), 1),
    ("T03", (1.0,), 0),
    ("T04", (0.125,) * 8, 12),
    ("T05", (0.045, 0.275, 0.455, 0.225), 4),
    ("T06", (0.5, 0.000001, 0.499999), 2),
)


def _source_geometry(model: SourceModel) -> tuple[np.ndarray, ...]:
    return tuple(
        array
        for source in (*model.solid.boundary_faces, *model.joints)
        for array in (
            source.region.frame.origin_xyz,
            source.region.frame.basis_xyz,
            source.region.outer_loop_uv,
        )
    )


def _run(tmp_path: Path, case_id: str):
    config = system_config()
    output = tmp_path / f"result-{case_id}"
    return reconstruct(reference_case(case_id), config, output_directory=output), config, output


@pytest.mark.parametrize(
    ("case_id", "expected_volumes", "expected_interfaces"),
    EXPECTED_CASES,
)
def test_p0_reference_case(
    tmp_path: Path,
    case_id: str,
    expected_volumes: tuple[float, ...],
    expected_interfaces: int,
) -> None:
    source = reference_case(case_id)
    before = tuple(array.copy() for array in _source_geometry(source))
    config = system_config()
    output = tmp_path / f"result-{case_id}"

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=expected_volumes,
        expected_interfaces=expected_interfaces,
        config=config,
        volume_atol=1e-9,
    )
    # 04 §5.2: known spatial regions must map 1:1 onto approved blocks.
    assert_partition_equivalent(result, REFERENCE_REGIONS[case_id])
    assert_approved_artifacts(result, output)
    for actual, expected in zip(_source_geometry(source), before, strict=True):
        np.testing.assert_array_equal(actual, expected)
        assert not actual.flags.writeable
    assert tuple(joint.source_id for joint in source.joints) == tuple(
        joint.source_id for joint in reference_case(case_id).joints
    )


def test_sv_t00_topology_counts(tmp_path: Path) -> None:
    result, _, _ = _run(tmp_path, "T00")
    system = result.validated_system.candidate_system
    network = system.arrangement.network
    assert len(network.vertices.vertices) == 8
    assert len(network.edges) == 24
    undirected = {
        frozenset((int(e.start_vertex_id), int(e.end_vertex_id))) for e in network.edges
    }
    assert len(undirected) == 12
    edge_by_id = {int(e.edge_id): e for e in network.edges}
    for edge in network.edges:
        twin = edge_by_id[int(edge.reverse_edge_id)]
        assert int(twin.reverse_edge_id) == int(edge.edge_id)
        assert twin.start_vertex_id == edge.end_vertex_id
    assert len(system.arrangement.faces) == 6
    assert all(
        BoundaryRole.ORIGINAL_EXTERIOR in iface.boundary_roles
        for iface in result.validated_system.interfaces
    )


def test_sv_t02_shared_face_area_orientation_and_source(tmp_path: Path) -> None:
    result, _, _ = _run(tmp_path, "T02")
    validated = result.validated_system
    system = validated.candidate_system
    joint_ifaces = [
        iface
        for iface in validated.interfaces
        if BoundaryRole.JOINT_INTERFACE in iface.boundary_roles
    ]
    assert len(joint_ifaces) == 1
    iface = joint_ifaces[0]
    assert tuple(str(s) for s in iface.source_ids) == ("joint-full-x",)
    polygons = face_polygons(result)
    assert polygon_area(polygons[int(iface.face_id)]) == pytest.approx(1.0, abs=1e-12)
    # Same FacePatch used by both blocks with opposite orientations.
    shells = {int(shell.shell_id): shell for shell in system.shells}
    orientations = sorted(
        face_use.orientation
        for block in system.blocks
        for face_use in shells[int(block.outer_shell_id)].face_uses
        if int(face_use.face_id) == int(iface.face_id)
    )
    assert orientations == [-1, 1]
    normal = polygon_area_vector(polygons[int(iface.face_id)])
    assert abs(abs(normal[0]) - 1.0) <= 1e-12


def test_sv_t04_degree_three_and_single_central_vertex(tmp_path: Path) -> None:
    result, _, _ = _run(tmp_path, "T04")
    graph = block_adjacency_graph(result)
    assert len(graph) == 8
    assert all(len(neighbors) == 3 for neighbors in graph.values())
    vertices = result.validated_system.candidate_system.arrangement.network.vertices.vertices
    central = [
        v for v in vertices if np.linalg.norm(np.asarray(v.xyz) - 0.5) <= 1e-9
    ]
    assert len(central) == 1


def test_sv_t05_four_cycle_adjacency(tmp_path: Path) -> None:
    result, _, _ = _run(tmp_path, "T05")
    graph = block_adjacency_graph(result)
    assert len(graph) == 4
    assert all(len(neighbors) == 2 for neighbors in graph.values())
    # Connected 2-regular graph on 4 nodes is exactly C4.
    start = next(iter(graph))
    seen, frontier = {start}, [start]
    while frontier:
        node = frontier.pop()
        for nxt in graph[node] - seen:
            seen.add(nxt)
            frontier.append(nxt)
    assert seen == set(graph)


def test_sv_t06_thin_block_chain(tmp_path: Path) -> None:
    result, _, _ = _run(tmp_path, "T06")
    mapping = assert_partition_equivalent(result, REFERENCE_REGIONS["T06"])
    graph = block_adjacency_graph(result)
    assert graph[mapping["thin"]] == {mapping["left"], mapping["right"]}
    assert mapping["left"] not in graph[mapping["right"]]
