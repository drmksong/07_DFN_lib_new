"""Independent S2 unit tests for paper benchmark metrics and CSV/JSON export."""

import csv
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest

from rockblocks import (
    PaperMetricsExporter,
    generate_paper_metrics,
    write_paper_metrics,
)
from rockblocks.api.public import embed_fractures, excavate_and_validate, reconstruct
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.builders import p0_config, reference_case, system_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def _p3_p4_config(*, excavation: bool = False, fracture_embedding: bool = False, multiple_shells: bool = False):
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            excavation=excavation,
            fracture_embedding=fracture_embedding,
            multiple_shells=multiple_shells,
            concave_polygons=True,
            faces_with_holes=True,
        ),
    )


def test_s2_t01_internal_fracture_metrics_without_backend_and_export(tmp_path: Path) -> None:
    model = reference_case("T01")
    cfg = _p3_p4_config(fracture_embedding=True)
    recon_dir = tmp_path / "recon"
    recon = reconstruct(model, cfg, output_directory=recon_dir)
    assert recon.validated_system is not None

    assert recon.working_model is not None
    emb = embed_fractures(
        model,
        recon.working_model,
        recon.validated_system,
        cfg,
        output_directory=tmp_path / "emb",
    )
    assert emb.is_success and emb.value is not None

    metrics_res = generate_paper_metrics(
        recon.validated_system,
        embedding=emb.value,
        artifact_directory=recon_dir,
        stage_durations_s={"reconstruct": 0.12, "embed": 0.03},
        source_model=model,
        backend=None,
    )
    assert metrics_res.status == OperationStatus.SUCCESS
    m = metrics_res.value
    assert m is not None
    assert m.block_count == 1
    assert m.block_volumes.total_m3 == pytest.approx(1.0, abs=1e-9)
    assert m.rock_volume_conservation_delta_m3 == pytest.approx(0.0, abs=1e-9)
    assert m.cavity_or_concave_block_count == 0
    assert m.boundary_roles["ORIGINAL_EXTERIOR"].face_count == 6
    assert m.boundary_roles["ORIGINAL_EXTERIOR"].area_m2 == pytest.approx(6.0, abs=1e-9)
    assert m.fracture_balance.patch_area_m2_by_role["INTERNAL"] == pytest.approx(0.25, abs=1e-9)
    assert m.fracture_balance.preservation_rate == pytest.approx(1.0, abs=1e-9)
    assert m.verification_gate_pass is True
    assert m.stage_durations_s["reconstruct"] == pytest.approx(0.12)

    out_dir = tmp_path / "metrics_out"
    export_res = write_paper_metrics(m, out_dir)
    assert export_res.status == OperationStatus.SUCCESS
    assert (out_dir / "metrics.json").exists()
    assert (out_dir / "metrics.csv").exists()

    payload = json.loads((out_dir / "metrics.json").read_text(encoding="utf-8"))
    assert payload["verification_gate_pass"] is True
    assert payload["block_count"] == 1

    with (out_dir / "metrics.csv").open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert any(row["metric"] == "block_count" and row["value"] == "1" for row in rows)


def test_s2_t02_shared_interface_not_double_counted(tmp_path: Path) -> None:
    model = reference_case("T02")
    cfg = _p3_p4_config(fracture_embedding=True)
    recon = reconstruct(model, cfg, output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    assert recon.working_model is not None
    emb = embed_fractures(
        model,
        recon.working_model,
        recon.validated_system,
        cfg,
        output_directory=tmp_path / "emb",
    )
    assert emb.is_success and emb.value is not None

    m = generate_paper_metrics(
        recon.validated_system,
        embedding=emb.value,
        source_model=model,
        artifact_directory=tmp_path / "recon",
    ).value
    assert m is not None
    assert m.block_count == 2
    assert m.block_volumes.minimum_m3 == pytest.approx(0.5, abs=1e-9)
    assert m.block_volumes.maximum_m3 == pytest.approx(0.5, abs=1e-9)
    assert m.boundary_roles["JOINT_INTERFACE"].area_m2 == pytest.approx(1.0, abs=1e-9)
    assert m.fracture_balance.patch_area_m2_by_role["SHARED"] == pytest.approx(1.0, abs=1e-9)
    # T02 joint spans [-0.25, 1.25]^2 = 2.25 m^2, of which 1.0 m^2 lies inside the unit cube
    assert m.fracture_balance.preservation_rate == pytest.approx(1.0 / 2.25, abs=1e-9)


def test_s2_post_excavation_cavity_lineage_and_free_faces(tmp_path: Path) -> None:
    model = reference_case("T00")
    cfg = _p3_p4_config(excavation=True, multiple_shells=True)
    recon = reconstruct(model, cfg, output_directory=tmp_path / "recon")
    assert recon.validated_system is not None

    cavity = tunnel_profile_to_solid(
        tunnel_polygon_xz_m=np.array([[-0.25, -0.25], [0.25, -0.25], [0.25, 0.25], [-0.25, 0.25]], dtype=float),
        length=0.5,
        axis="y",
        center=(0.5, 0.5, 0.5),
    )
    res_exc = excavate_and_validate(
        recon.validated_system,
        ExcavationRequest(stage_id="sv-x04", excavation_solid=cavity, length_unit="m"),
        cfg,
        output_directory=tmp_path / "carve_val",
    )
    assert res_exc.is_success and res_exc.value is not None
    val_system = res_exc.value.validated_system
    assert val_system is not None

    exporter = PaperMetricsExporter()
    res = exporter.export(
        val_system,
        tmp_path / "paper_metrics",
        lineage=res_exc.value.lineage,
        artifact_directory=tmp_path / "carve_val",
        original_volume_m3=1.0,
    )
    assert res.status == OperationStatus.SUCCESS
    payload = json.loads((tmp_path / "paper_metrics" / "metrics.json").read_text(encoding="utf-8"))
    assert payload["block_volume_statistics"]["total_m3"] == pytest.approx(0.875, abs=1e-9)
    assert payload["cavity_or_concave_block_count"] == 1
    assert payload["lineage_distribution"]["modified"] == 1
    assert payload["boundary_roles"]["EXCAVATION_FREE_FACE"]["face_count"] == 6
    assert payload["boundary_roles"]["EXCAVATION_FREE_FACE"]["area_m2"] == pytest.approx(1.5, abs=1e-9)


def test_s2_missing_optional_inputs_and_invalid_unit(tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None

    res = generate_paper_metrics(recon.validated_system)
    assert res.status == OperationStatus.SUCCESS
    m = res.value
    assert m is not None
    assert m.rock_volume_conservation_delta_m3 is None
    assert m.fracture_balance.preservation_rate is None
    assert m.verification_gate_pass is False
    assert len(m.metric_limitations) >= 2

    bad = generate_paper_metrics(recon.validated_system, length_unit="ft")
    assert bad.status == OperationStatus.FAILED
