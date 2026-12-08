"""Assertions shared by P0 system-verification cases.

The spatial-correspondence helpers here are deliberately independent of the
geometry backend: block geometry is rebuilt from the approved arrangement's
vertex coordinates and every block is checked with explicit half-space tests
(all P0 reference blocks are convex polyhedra, which the helper asserts).
"""

from dataclasses import dataclass
from itertools import permutations
import json
from pathlib import Path
from typing import Callable, Mapping, Sequence

import numpy as np

from rockblocks.application.config import RunConfig
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from tests.fixtures.builders import system_config


def require_approved(
    result: ReconstructionRunResult,
) -> None:
    assert result.status == OperationStatus.SUCCESS, result.diagnostics
    assert result.validated_system is not None


def block_volumes(
    result: ReconstructionRunResult,
    config: RunConfig | None = None,
) -> tuple[float, ...]:
    require_approved(result)
    assert result.validated_system is not None
    system = result.validated_system.candidate_system
    backend = PythonGeometryBackend((config or system_config()).tolerances)
    shells = {
        shell.shell_id: shell
        for shell in system.shells
    }
    volumes = []
    for block in system.blocks:
        measured = backend.measure_shell(
            shells[block.outer_shell_id],
            system.arrangement,
        )
        assert measured.is_success and measured.value is not None
        vol = float(measured.value.value)
        for cav_id in block.cavity_shell_ids:
            cav_measured = backend.measure_shell(shells[cav_id], system.arrangement)
            assert cav_measured.is_success and cav_measured.value is not None
            vol += float(cav_measured.value.value)
        volumes.append(vol)
    return tuple(sorted(volumes))


def assert_case(
    result: ReconstructionRunResult,
    *,
    expected_volumes: tuple[float, ...],
    expected_interfaces: int,
    config: RunConfig | None = None,
    volume_atol: float = 1e-9,
) -> None:
    require_approved(result)
    assert result.validated_system is not None
    system = result.validated_system.candidate_system
    assert len(system.blocks) == len(expected_volumes)
    internal_interfaces = tuple(
        interface
        for interface in result.validated_system.interfaces
        if BoundaryRole.JOINT_INTERFACE in interface.boundary_roles
    )
    assert len(internal_interfaces) == expected_interfaces
    np.testing.assert_allclose(
        block_volumes(result, config),
        sorted(expected_volumes),
        rtol=1e-8,
        atol=volume_atol,
    )


# ---------------------------------------------------------------------------
# Independent geometry reconstruction from the approved arrangement
# ---------------------------------------------------------------------------


def face_polygons(result: ReconstructionRunResult) -> dict[int, np.ndarray]:
    """Return ``face_id -> (N, 3)`` loop coordinates rebuilt from vertices."""
    require_approved(result)
    system = result.validated_system.candidate_system
    network = system.arrangement.network
    xyz_by_vertex = {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=float)
        for vertex in network.vertices.vertices
    }
    edge_by_id = {int(edge.edge_id): edge for edge in network.edges}
    polygons: dict[int, np.ndarray] = {}
    for face in system.arrangement.faces:
        points = []
        for edge_id in face.outer_loop.edge_ids:
            edge = edge_by_id[int(edge_id)]
            points.append(xyz_by_vertex[int(edge.start_vertex_id)])
        polygons[int(face.face_id)] = np.array(points, dtype=float)
    return polygons


def polygon_area_vector(points: np.ndarray) -> np.ndarray:
    """Newell area vector (|v| == polygon area)."""
    origin = points[0]
    total = np.zeros(3)
    for index in range(1, len(points) - 1):
        total += np.cross(points[index] - origin, points[index + 1] - origin)
    return 0.5 * total


def polygon_area(points: np.ndarray) -> float:
    return float(np.linalg.norm(polygon_area_vector(points)))


@dataclass(frozen=True)
class _ConvexBlock:
    block_id: int
    vertices: np.ndarray
    planes: tuple[tuple[np.ndarray, float], ...]  # (outward unit normal, offset)


def _convex_blocks(result: ReconstructionRunResult, tol: float) -> list[_ConvexBlock]:
    system = result.validated_system.candidate_system
    polygons = face_polygons(result)
    network = system.arrangement.network
    xyz_by_vertex = {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=float)
        for vertex in network.vertices.vertices
    }
    edge_by_id = {int(edge.edge_id): edge for edge in network.edges}
    faces_by_id = {int(face.face_id): face for face in system.arrangement.faces}
    shells = {int(shell.shell_id): shell for shell in system.shells}
    blocks: list[_ConvexBlock] = []
    for block in system.blocks:
        shell = shells[int(block.outer_shell_id)]
        face_ids = [int(face_use.face_id) for face_use in shell.face_uses]
        unique_vertex_ids = sorted(
            {
                int(edge_by_id[int(edge_id)].start_vertex_id)
                for fid in face_ids
                for edge_id in faces_by_id[fid].outer_loop.edge_ids
            }
        )
        vertices = np.vstack([xyz_by_vertex[vid] for vid in unique_vertex_ids])
        centroid = vertices.mean(axis=0)
        planes = []
        for face_id in face_ids:
            pts = polygons[face_id]
            normal = polygon_area_vector(pts)
            normal = normal / np.linalg.norm(normal)
            offset = float(np.dot(normal, pts.mean(axis=0)))
            if float(np.dot(normal, centroid)) - offset > 0.0:
                normal, offset = -normal, -offset
            # Convexity guard: every block vertex must lie inside this plane.
            assert np.all(vertices @ normal - offset <= tol), (
                f"Block {int(block.block_id)} is not convex; independent "
                "half-space correspondence test is not applicable"
            )
            planes.append((normal, offset))
        blocks.append(_ConvexBlock(int(block.block_id), vertices, tuple(planes)))
    return blocks


def _strictly_inside(block: _ConvexBlock, point: np.ndarray, margin: float) -> bool:
    return all(float(np.dot(n, point)) - d < -margin for n, d in block.planes)


def _convex_volume(block: _ConvexBlock, polygons_by_plane: list[np.ndarray]) -> float:
    centroid = block.vertices.mean(axis=0)
    volume = 0.0
    for pts in polygons_by_plane:
        volume += abs(float(np.dot(polygon_area_vector(pts), pts[0] - centroid))) / 3.0
    return volume


def block_adjacency_graph(result: ReconstructionRunResult) -> dict[int, set[int]]:
    require_approved(result)
    validated = result.validated_system
    graph: dict[int, set[int]] = {
        int(block.block_id): set() for block in validated.candidate_system.blocks
    }
    for interface in validated.interfaces:
        a = interface.side_a.block_id
        b = interface.side_b.block_id
        if a is None or b is None:
            continue
        assert BoundaryRole.JOINT_INTERFACE in interface.boundary_roles
        graph[int(a)].add(int(b))
        graph[int(b)].add(int(a))
    return graph


def assert_adjacency_graph_equivalent(
    graph_a: Mapping[int, set[int]],
    graph_b: Mapping[int, set[int]],
) -> None:
    """Exact (unlabeled) graph isomorphism for small block graphs."""
    nodes_a = sorted(graph_a)
    nodes_b = sorted(graph_b)
    assert len(nodes_a) == len(nodes_b)
    assert sorted(len(graph_a[n]) for n in nodes_a) == sorted(
        len(graph_b[n]) for n in nodes_b
    )
    edges_a = {frozenset((u, v)) for u in nodes_a for v in graph_a[u]}
    edges_b = {frozenset((u, v)) for u in nodes_b for v in graph_b[u]}
    assert len(edges_a) == len(edges_b)
    for perm in permutations(nodes_b):
        mapping = dict(zip(nodes_a, perm))
        if all(
            frozenset(mapping[x] for x in edge) in edges_b for edge in edges_a
        ):
            return
    raise AssertionError("Block adjacency graphs are not isomorphic")


@dataclass(frozen=True)
class ExpectedRegion:
    name: str
    point_xyz: tuple[float, float, float]
    volume: float
    neighbors: frozenset[str] | None = None


def assert_partition_equivalent(
    result: ReconstructionRunResult,
    expected_regions: Sequence[ExpectedRegion],
    *,
    transform_point: Callable[[np.ndarray], np.ndarray] | None = None,
    volume_scale: float = 1.0,
    length_scale: float = 1.0,
    volume_rtol: float = 1e-8,
) -> dict[str, int]:
    """Assert a 1:1 correspondence between known spatial regions and blocks.

    Each representative point (mapped through ``transform_point``) must lie
    strictly inside exactly one approved block, every block must be hit by
    exactly one region, each block volume must match the region volume, and
    (when provided) labelled neighbourhoods must match the block adjacency.
    """
    require_approved(result)
    system = result.validated_system.candidate_system
    assert len(system.blocks) == len(expected_regions)
    tol = 1e-9 * length_scale * 10.0
    blocks = _convex_blocks(result, tol)
    polygons = face_polygons(result)
    shells = {int(shell.shell_id): shell for shell in system.shells}
    block_by_id = {int(block.block_id): block for block in system.blocks}

    mapping: dict[str, int] = {}
    for region in expected_regions:
        point = np.asarray(region.point_xyz, dtype=float)
        if transform_point is not None:
            point = np.asarray(transform_point(point), dtype=float)
        hits = [b.block_id for b in blocks if _strictly_inside(b, point, tol)]
        assert len(hits) == 1, (
            f"Region {region.name} at {point} hit blocks {hits}; expected exactly one"
        )
        mapping[region.name] = hits[0]
    assert len(set(mapping.values())) == len(expected_regions), (
        f"Region-to-block mapping is not a bijection: {mapping}"
    )

    for region in expected_regions:
        convex = next(b for b in blocks if b.block_id == mapping[region.name])
        shell = shells[int(block_by_id[convex.block_id].outer_shell_id)]
        volume = _convex_volume(
            convex, [polygons[int(fu.face_id)] for fu in shell.face_uses]
        )
        expected = region.volume * volume_scale
        assert abs(volume - expected) <= volume_rtol * max(expected, 1e-300) + 1e-12 * volume_scale, (
            f"Region {region.name}: block volume {volume} != expected {expected}"
        )

    if any(region.neighbors is not None for region in expected_regions):
        graph = block_adjacency_graph(result)
        inverse = {block_id: name for name, block_id in mapping.items()}
        for region in expected_regions:
            if region.neighbors is None:
                continue
            actual = {inverse[n] for n in graph[mapping[region.name]]}
            assert actual == set(region.neighbors), (
                f"Region {region.name}: neighbours {actual} != {set(region.neighbors)}"
            )
    return mapping


# ---------------------------------------------------------------------------
# Known reference-case regions (04 §10)
# ---------------------------------------------------------------------------


def _fs(*names: str) -> frozenset[str]:
    return frozenset(names)


def _t04_regions() -> tuple[ExpectedRegion, ...]:
    regions = []
    for ix in (0, 1):
        for iy in (0, 1):
            for iz in (0, 1):
                name = f"o{ix}{iy}{iz}"
                neighbors = _fs(
                    f"o{1 - ix}{iy}{iz}", f"o{ix}{1 - iy}{iz}", f"o{ix}{iy}{1 - iz}"
                )
                regions.append(
                    ExpectedRegion(
                        name,
                        (0.25 + 0.5 * ix, 0.25 + 0.5 * iy, 0.25 + 0.5 * iz),
                        0.125,
                        neighbors,
                    )
                )
    return tuple(regions)


REFERENCE_REGIONS: dict[str, tuple[ExpectedRegion, ...]] = {
    "T00": (ExpectedRegion("cube", (0.5, 0.5, 0.5), 1.0, _fs()),),
    "T01": (ExpectedRegion("cube", (0.1, 0.1, 0.1), 1.0, _fs()),),
    "T02": (
        ExpectedRegion("left", (0.25, 0.5, 0.5), 0.5, _fs("right")),
        ExpectedRegion("right", (0.75, 0.5, 0.5), 0.5, _fs("left")),
    ),
    "T03": (ExpectedRegion("cube", (0.1, 0.1, 0.1), 1.0, _fs()),),
    "T04": _t04_regions(),
    # x = 0.5 and the oblique plane x + y = 0.8 (04 §9.2 / §10 SV-T05).
    # a: x>0.5 & x+y<0.8, b: x<0.5 & x+y<0.8, c: x<0.5 & x+y>0.8, d: x>0.5 & x+y>0.8
    "T05": (
        ExpectedRegion("a", (0.6, 0.1, 0.5), 0.045, _fs("b", "d")),
        ExpectedRegion("b", (0.2, 0.2, 0.5), 0.275, _fs("a", "c")),
        ExpectedRegion("c", (0.3, 0.9, 0.5), 0.225, _fs("b", "d")),
        ExpectedRegion("d", (0.8, 0.8, 0.5), 0.455, _fs("a", "c")),
    ),
    "T06": (
        ExpectedRegion("left", (0.25, 0.5, 0.5), 0.5, _fs("thin")),
        ExpectedRegion("thin", (0.5000005, 0.5, 0.5), 0.000001, _fs("left", "right")),
        ExpectedRegion("right", (0.75, 0.5, 0.5), 0.499999, _fs("thin")),
    ),
}


# ---------------------------------------------------------------------------
# Approved artifact contract (03 §31–§34)
# ---------------------------------------------------------------------------


def assert_approved_artifacts(
    result: ReconstructionRunResult,
    output_dir: Path,
    *,
    expected_profile_id: str = "p0-system",
    expect_checkpoints: bool = True,
) -> None:
    require_approved(result)
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["artifact_schema_version"] == "p0.v1"
    assert manifest["run_id"]
    for key in (
        "code_version",
        "backend_name",
        "backend_version",
        "requested_capabilities",
        "backend_capabilities",
        "executed_stages",
        "model_revision",
        "repair_history_ref",
    ):
        assert key in manifest, key
    assert manifest["final_status"] == "success"
    assert manifest["candidate_present"] is True
    assert manifest["validated_present"] is True
    assert manifest["backend_capabilities"] is not None
    assert manifest["executed_stages"][-1] == "approval"
    for key in ("tolerances", "normalization_policy", "repair_policy", "verification_profile"):
        assert key in manifest["settings"], key
    assert manifest["verification_report_ref"] == result.validated_system.verification_report_ref

    report_path = output_dir / result.validated_system.verification_report_ref
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["artifact_schema_version"] == "p0.v1"
    assert report["run_id"] == manifest["run_id"]
    assert report["profile_id"] == expected_profile_id
    assert report["passed"] is True
    assert report["checks"]
    for check in report["checks"]:
        assert check["executed"] is True
        assert check["status"] == "pass"
        assert check["method"]
        assert "diagnostics" in check
        assert "evidence_refs" in check

    summary = (output_dir / "verification_summary.md").read_text(encoding="utf-8")
    assert expected_profile_id in summary
    for check in report["checks"]:
        assert check["check_id"] in summary

    if expect_checkpoints:
        checkpoint_dir = output_dir / "checkpoints"
        stage_files = sorted(checkpoint_dir.glob("*.json"))
        assert stage_files
        names = {path.stem for path in stage_files}
        for stage in manifest["executed_stages"]:
            assert stage in names, stage
        for path in stage_files:
            payload = json.loads(path.read_text(encoding="utf-8"))
            assert payload["stage_name"] == path.stem
            assert payload["config_ref"] == "manifest.json"
            if payload["array_ref"] is not None:
                with np.load(output_dir / payload["array_ref"], allow_pickle=False) as arrays:
                    assert set(payload["array_keys"]) == set(arrays.files)
