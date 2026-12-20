"""M3 tests: CLI/pipeline --extraction-mode infinite-merge & Method 1 vs Method 2 cross-check."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rockblocks.api.public import _prepare_backend, reconstruct
from rockblocks.application.paper_pipeline import (
    load_paper_run_config,
    run_paper_experiment,
)
from rockblocks.cli import build_parser, main as cli_main
from rockblocks.domain.enums import OperationStatus
from tests.fixtures.builders import reference_case, system_config


def _block_volumes(recon, config) -> list[float]:
    backend = _prepare_backend(config).value
    assert backend is not None
    system = recon.candidate_system
    assert system is not None
    shells_by_id = {int(s.shell_id): s for s in system.shells}
    out: list[float] = []
    for block in system.blocks:
        vol = float(
            backend.measure_shell(
                shells_by_id[int(block.outer_shell_id)],
                system.arrangement,
            ).value.value
        )
        for cav_id in block.cavity_shell_ids:
            vol += float(
                backend.measure_shell(
                    shells_by_id[int(cav_id)],
                    system.arrangement,
                ).value.value
            )
        out.append(vol)
    return sorted(out)


def _block_geometry_signatures(
    recon, config
) -> list[tuple[float, tuple[float, float, float], tuple[float, ...], float]]:
    """Return sorted per-block (volume, centroid, aabb6, surface_area) signatures."""
    import numpy as np

    backend = _prepare_backend(config).value
    assert backend is not None
    system = recon.candidate_system
    assert system is not None

    shells_by_id = {int(s.shell_id): s for s in system.shells}
    faces_by_id = {int(f.face_id): f for f in system.arrangement.faces}
    edges_by_id = {int(e.edge_id): e for e in system.arrangement.network.edges}
    verts_by_id = {
        int(v.vertex_id): np.asarray(v.xyz, dtype=np.float64)
        for v in system.arrangement.network.vertices.vertices
    }

    def _loop_pts(edge_ids: tuple[int, ...]) -> list[np.ndarray]:
        return [
            verts_by_id[int(edges_by_id[int(eid)].start_vertex_id)]
            for eid in edge_ids
        ]

    def _loop_area_3d(pts: list[np.ndarray]) -> float:
        if len(pts) < 3:
            return 0.0
        origin = pts[0]
        acc = np.zeros(3, dtype=np.float64)
        for i in range(1, len(pts) - 1):
            acc += np.cross(pts[i] - origin, pts[i + 1] - origin)
        return 0.5 * float(np.linalg.norm(acc))

    sigs: list[tuple[float, tuple[float, float, float], tuple[float, ...], float]] = []
    for block in system.blocks:
        shell_ids = [int(block.outer_shell_id), *(int(c) for c in block.cavity_shell_ids)]
        vol = 0.0
        surf_area = 0.0
        all_pts: list[np.ndarray] = []
        for sid in shell_ids:
            shell = shells_by_id[sid]
            vol += float(backend.measure_shell(shell, system.arrangement).value.value)
            for df in shell.face_uses:
                face = faces_by_id[int(df.face_id)]
                outer_pts = _loop_pts(face.outer_loop.edge_ids)
                all_pts.extend(outer_pts)
                area = _loop_area_3d(outer_pts)
                for hole in face.inner_loops:
                    area -= _loop_area_3d(_loop_pts(hole.edge_ids))
                surf_area += area
        pts_arr = np.vstack(all_pts)
        aabb_min = np.min(pts_arr, axis=0)
        aabb_max = np.max(pts_arr, axis=0)
        unique_pts = np.unique(np.round(pts_arr, 9), axis=0)
        centroid = np.mean(unique_pts, axis=0)
        sigs.append(
            (
                vol,
                (float(centroid[0]), float(centroid[1]), float(centroid[2])),
                (
                    float(aabb_min[0]),
                    float(aabb_min[1]),
                    float(aabb_min[2]),
                    float(aabb_max[0]),
                    float(aabb_max[1]),
                    float(aabb_max[2]),
                ),
                surf_area,
            )
        )
    return sorted(
        sigs,
        key=lambda s: (
            round(s[0], 6),
            round(s[1][0], 6),
            round(s[1][1], 6),
            round(s[1][2], 6),
        ),
    )


def _total_interface_area(recon, config) -> float:
    del config
    import numpy as np

    system = recon.candidate_system
    validated = recon.validated_system
    assert system is not None and validated is not None
    faces_by_id = {int(f.face_id): f for f in system.arrangement.faces}
    edges_by_id = {int(e.edge_id): e for e in system.arrangement.network.edges}
    verts_by_id = {
        int(v.vertex_id): np.asarray(v.xyz, dtype=np.float64)
        for v in system.arrangement.network.vertices.vertices
    }

    def _loop_area_3d(edge_ids: tuple[int, ...]) -> float:
        pts: list[np.ndarray] = []
        for eid in edge_ids:
            edge = edges_by_id[int(eid)]
            pts.append(verts_by_id[int(edge.start_vertex_id)])
        if len(pts) < 3:
            return 0.0
        origin = pts[0]
        acc = np.zeros(3, dtype=np.float64)
        for i in range(1, len(pts) - 1):
            acc += np.cross(pts[i] - origin, pts[i + 1] - origin)
        return 0.5 * float(np.linalg.norm(acc))

    total = 0.0
    for iface in validated.interfaces:
        face = faces_by_id[int(iface.face_id)]
        area = _loop_area_3d(face.outer_loop.edge_ids)
        for hole in face.inner_loops:
            area -= _loop_area_3d(hole.edge_ids)
        total += area
    return total


@pytest.mark.parametrize("case_id", ("T00", "T01", "T02", "T03", "T04", "T05", "T06"))
def test_m3_reconstruct_method1_matches_method2_counts_volumes_and_interface_area(
    tmp_path: Path,
    case_id: str,
) -> None:
    cfg = system_config()
    src = reference_case(case_id)

    res_m2 = reconstruct(
        src,
        cfg,
        output_directory=tmp_path / f"{case_id}_brep",
        extraction_mode="brep",
    )
    res_m1 = reconstruct(
        src,
        cfg,
        output_directory=tmp_path / f"{case_id}_infinite_merge",
        extraction_mode="infinite-merge",
    )
    assert res_m2.status == OperationStatus.SUCCESS, res_m2.diagnostics
    assert res_m1.status == OperationStatus.SUCCESS, res_m1.diagnostics
    assert res_m2.candidate_system is not None
    assert res_m1.candidate_system is not None

    assert len(res_m1.candidate_system.blocks) == len(res_m2.candidate_system.blocks)
    assert _block_volumes(res_m1, cfg) == pytest.approx(
        _block_volumes(res_m2, cfg),
        rel=1e-6,
        abs=1e-9,
    )
    assert _total_interface_area(res_m1, cfg) == pytest.approx(
        _total_interface_area(res_m2, cfg),
        rel=1e-6,
        abs=1e-6,
    )
    sigs_m1 = _block_geometry_signatures(res_m1, cfg)
    sigs_m2 = _block_geometry_signatures(res_m2, cfg)
    assert len(sigs_m1) == len(sigs_m2)
    for (v1, c1, b1, a1), (v2, c2, b2, a2) in zip(sigs_m1, sigs_m2, strict=True):
        assert v1 == pytest.approx(v2, rel=1e-6, abs=1e-9)
        assert c1 == pytest.approx(c2, rel=1e-6, abs=1e-6)
        assert b1 == pytest.approx(b2, rel=1e-6, abs=1e-6)
        assert a1 == pytest.approx(a2, rel=1e-6, abs=1e-6)


def test_m3_reconstruct_rejects_invalid_extraction_mode(tmp_path: Path) -> None:
    cfg = system_config()
    src = reference_case("T00")
    res = reconstruct(
        src,
        cfg,
        output_directory=tmp_path / "invalid_mode",
        extraction_mode="unsupported-mode",
    )
    assert res.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_EXTRACTION_MODE" for d in res.diagnostics)


def test_m3_cli_parser_supports_extraction_mode_and_infinite_merge_flag() -> None:
    parser = build_parser()
    args_default = parser.parse_args(["input.json", "--output", "out/run"])
    assert args_default.extraction_mode == "brep"

    args_mode = parser.parse_args(
        ["input.json", "--output", "out/run", "--extraction-mode", "infinite-merge"]
    )
    assert args_mode.extraction_mode == "infinite-merge"

    args_flag = parser.parse_args(
        ["input.json", "--output", "out/run", "--infinite-merge"]
    )
    assert args_flag.extraction_mode == "infinite-merge"


def test_m3_pipeline_and_cli_infinite_merge_matches_brep_with_metrics_and_vtk(
    tmp_path: Path,
) -> None:
    cfg = load_paper_run_config(None)
    # Build a small finite-joint JSON input (20x20x20 box + 1 interior finite joint + tunnel)
    model_json = {
        "case_name": "m3_small_finite_tunnel",
        "geometry": {
            "domain": {
                "x_min": 0.0,
                "y_min": 0.0,
                "z_min": 0.0,
                "x_length": 10.0,
                "y_length": 10.0,
                "z_length": 10.0,
            },
            "joints_mode": "known",
            "known_joints": [
                {
                    "center_x": 5.0,
                    "center_y": 5.0,
                    "center_z": 5.0,
                    "dip_deg": 0.0,
                    "dip_direction_deg": 0.0,
                    "radius": 20.0,
                },
                {
                    "center_x": 2.0,
                    "center_y": 5.0,
                    "center_z": 5.0,
                    "dip_deg": 90.0,
                    "dip_direction_deg": 90.0,
                    "radius": 2.0,
                },
            ],
            "tunnel": {
                "radius": 1.5,
                "length": 10.0,
                "axis": "y",
                "axis_angle_deg": 0.0,
                "center_x": 5.0,
                "center_y": 5.0,
                "center_z": 5.0,
                "profile": "circle",
                "n_sides": 12,
            },
        },
    }
    input_path = tmp_path / "small_finite.json"
    input_path.write_text(json.dumps(model_json), encoding="utf-8")

    out_brep = tmp_path / "run_brep"
    out_m1 = tmp_path / "run_m1"

    res_brep = run_paper_experiment(
        input_path,
        cfg,
        output_directory=out_brep,
        occt_excavation=True,
        extraction_mode="brep",
        export_result_bundle=True,
    )
    assert res_brep.is_success and res_brep.value is not None, res_brep.diagnostics

    rc = cli_main(
        [
            str(input_path),
            "--output",
            str(out_m1),
            "--occt",
            "--infinite-merge",
            "--no-embed-fractures",
            "--export-result-bundle",
        ]
    )
    assert rc == 0
    assert (out_m1 / "paper_metrics" / "metrics.json").is_file()
    assert (out_m1 / "vtk" / "visualization.vtm").is_file()
    assert (out_m1 / "result_bundle").is_dir()

    metrics_brep = json.loads(
        (out_brep / "paper_metrics" / "metrics.json").read_text(encoding="utf-8")
    )
    metrics_m1 = json.loads(
        (out_m1 / "paper_metrics" / "metrics.json").read_text(encoding="utf-8")
    )
    assert metrics_m1["block_count"] == metrics_brep["block_count"], (metrics_m1, metrics_brep)
    assert metrics_m1["block_volume_statistics"]["total_m3"] == pytest.approx(
        metrics_brep["block_volume_statistics"]["total_m3"],
        rel=1e-6,
        abs=1e-6,
    )
    assert metrics_m1["boundary_roles"].keys() == metrics_brep["boundary_roles"].keys()
    for role in metrics_brep["boundary_roles"]:
        assert metrics_m1["boundary_roles"][role]["area_m2"] == pytest.approx(
            metrics_brep["boundary_roles"][role]["area_m2"],
            rel=1e-6,
            abs=1e-6,
        )

    # Also compare post-excavation individual block volumes from metrics.csv
    import csv

    def _csv_metrics(path: Path) -> dict[str, str]:
        with path.open("r", encoding="utf-8") as fh:
            return {row["metric"]: row["value"] for row in csv.DictReader(fh)}

    csv_brep = _csv_metrics(out_brep / "paper_metrics" / "metrics.csv")
    csv_m1 = _csv_metrics(out_m1 / "paper_metrics" / "metrics.csv")
    assert csv_m1["block_count"] == csv_brep["block_count"]
    for stat_key in (
        "block_volume_min_m3",
        "block_volume_max_m3",
        "block_volume_mean_m3",
        "block_volume_total_m3",
    ):
        if stat_key in csv_brep and stat_key in csv_m1:
            assert float(csv_m1[stat_key]) == pytest.approx(
                float(csv_brep[stat_key]), rel=1e-6, abs=1e-6
            )
