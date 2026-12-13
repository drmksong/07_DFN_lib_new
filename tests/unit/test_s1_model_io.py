"""Independent S1 unit tests for JsonModelReader, CsvJointReader, and FileModelReader."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from rockblocks import (
    CsvJointReader,
    FileModelReader,
    JsonModelReader,
    ModelInputBundle,
)
from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.geometry import EllipseRegion, PolygonRegion
from tests.fixtures.builders import p0_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]

_DLO_EXAMPLE = Path(
    "/Users/myungkyusong/Documents/Develop/09. DFN/05. DLO ori/src_dlo/cases/example_hdcloudjnt_tundemo_204.json"
)


def test_s1_reads_dlo_ori_example_json_and_tunnel_bundle() -> None:
    if not _DLO_EXAMPLE.exists():
        pytest.skip("Reference dlo_ori example file not present")

    reader = JsonModelReader()
    model_res = reader.read(_DLO_EXAMPLE)
    assert model_res.status == OperationStatus.SUCCESS
    assert model_res.value is not None
    assert model_res.value.length_unit == "m"
    assert len(model_res.value.solid.boundary_faces) == 6
    assert len(model_res.value.joints) == 26

    bundle_res = reader.read_bundle(_DLO_EXAMPLE)
    assert bundle_res.status == OperationStatus.SUCCESS
    assert isinstance(bundle_res.value, ModelInputBundle)
    assert len(bundle_res.value.excavation_requests) == 1
    req = bundle_res.value.excavation_requests[0]
    assert req.length_unit == "m"
    # 38-point tunnel polygon + 2 end caps = 40 boundary faces
    assert len(req.excavation_solid.boundary_faces) == 40


def test_s1_json_shapes_orientations_sequence_and_reconstruct(tmp_path: Path) -> None:
    scenario = {
        "length_unit": "m",
        "box3d": {"min_xyz": [0.0, 0.0, 0.0], "max_xyz": [1.0, 1.0, 1.0]},
        "joints": [
            {
                "id": "j_rect",
                "shape": "rectangle",
                "center": [0.5, 0.5, 0.5],
                "normal_xyz": [1.0, 0.0, 0.0],
                "width": 2.0,
                "height": 2.0,
            },
            {
                "id": "j_circle",
                "shape": "circle",
                "center": [0.5, 0.5, 0.5],
                "nx": 0.0,
                "ny": 0.0,
                "nz": 1.0,
                "radius": 0.4,
                "segments": 16,
            },
            {
                "id": "j_ellipse",
                "shape": "ellipse",
                "center": [0.5, 0.5, 0.5],
                "dip_deg": 0.0,
                "dip_direction_deg": 0.0,
                "semi_major": 0.4,
                "semi_minor": 0.2,
                "segments": 16,
            },
            {
                "id": "j_poly",
                "shape": "polygon",
                "center": [0.5, 0.5, 0.5],
                "normal_xyz": [0.0, 1.0, 0.0],
                "outer_loop_uv": [[-0.2, -0.2], [0.2, -0.2], [0.2, 0.2], [-0.2, 0.2]],
            },
        ],
        "excavation_sequence": [
            {
                "stage_id": "step_1",
                "radius": 0.2,
                "n_sides": 12,
                "length": 0.5,
                "axis": "y",
                "center": [0.5, 0.25, 0.5],
            },
            {
                "stage_id": "step_2",
                "radius": 0.2,
                "n_sides": 12,
                "length": 0.5,
                "axis": "y",
                "center": [0.5, 0.75, 0.5],
            },
        ],
    }
    json_path = tmp_path / "scenario.json"
    json_path.write_text(json.dumps(scenario), encoding="utf-8")

    bundle_res = JsonModelReader().read_bundle(json_path)
    assert bundle_res.status == OperationStatus.SUCCESS
    bundle = bundle_res.value
    assert bundle is not None
    assert len(bundle.source_model.joints) == 4
    assert isinstance(bundle.source_model.joints[0].region, PolygonRegion)
    assert isinstance(bundle.source_model.joints[1].region, PolygonRegion)
    assert isinstance(bundle.source_model.joints[2].region, PolygonRegion)
    assert isinstance(bundle.source_model.joints[3].region, PolygonRegion)
    assert [req.stage_id for req in bundle.excavation_requests] == ["step_1", "step_2"]

    # Verify the first rectangular joint cleanly reconstructs into 2 blocks
    rect_only = JsonModelReader().read(
        tmp_path / "rect_only.json"
        if False
        else json_path
    )
    assert rect_only.value is not None
    single_joint_model = type(rect_only.value)(
        solid=rect_only.value.solid,
        joints=(rect_only.value.joints[0],),
        length_unit=rect_only.value.length_unit,
        metadata={},
    )
    recon = reconstruct(single_joint_model, p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    assert len(recon.validated_system.candidate_system.blocks) == 2


def test_s1_csv_joint_reader_and_file_dispatch(tmp_path: Path) -> None:
    base_json = tmp_path / "base.json"
    base_json.write_text(
        json.dumps(
            {
                "length_unit": "m",
                "box3d": {"min_xyz": [0.0, 0.0, 0.0], "max_xyz": [2.0, 2.0, 2.0]},
                "joints": [],
            }
        ),
        encoding="utf-8",
    )
    base_model = FileModelReader().read(base_json).value
    assert base_model is not None

    csv_path = tmp_path / "joints.csv"
    csv_path.write_text(
        "\n".join(
            [
                "joint_id,center_x,center_y,center_z,dip_deg,dip_direction_deg,radius,segments,length_unit",
                "j1,1.0,1.0,1.0,90,90,0.8,16,m",
                "j2,1.0,1.0,1.0,0,0,0.6,12,m",
            ]
        ),
        encoding="utf-8",
    )

    csv_reader = CsvJointReader(base_source_model=base_model)
    res = csv_reader.read(csv_path)
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    assert len(res.value.solid.boundary_faces) == 6
    assert len(res.value.joints) == 2

    # FileModelReader dispatch for .json and rejection for unknown extension
    assert FileModelReader().read(base_json).status == OperationStatus.SUCCESS
    txt_path = tmp_path / "bad.txt"
    txt_path.write_text("hello", encoding="utf-8")
    assert FileModelReader().read(txt_path).status == OperationStatus.FAILED


def test_s1_rejects_missing_or_invalid_units_coordinates_and_duplicates(tmp_path: Path) -> None:
    reader = JsonModelReader()

    # 1. Missing length_unit on non-DLO JSON
    missing_unit = tmp_path / "missing_unit.json"
    missing_unit.write_text(
        json.dumps({"box3d": {"min_xyz": [0, 0, 0], "max_xyz": [1, 1, 1]}, "joints": []}),
        encoding="utf-8",
    )
    assert reader.read(missing_unit).status == OperationStatus.FAILED

    # 2. Unsupported unit 'ft'
    bad_unit = tmp_path / "bad_unit.json"
    bad_unit.write_text(
        json.dumps({"length_unit": "ft", "box3d": {"min_xyz": [0, 0, 0], "max_xyz": [1, 1, 1]}, "joints": []}),
        encoding="utf-8",
    )
    assert reader.read(bad_unit).status == OperationStatus.FAILED

    # 3. Conflicting unit declarations
    conflict_unit = tmp_path / "conflict_unit.json"
    conflict_unit.write_text(
        json.dumps(
            {
                "length_unit": "m",
                "unit": "mm",
                "box3d": {"min_xyz": [0, 0, 0], "max_xyz": [1, 1, 1]},
                "joints": [],
            }
        ),
        encoding="utf-8",
    )
    assert reader.read(conflict_unit).status == OperationStatus.FAILED

    # 4. Duplicate joint source_id
    dup_id = tmp_path / "dup_id.json"
    dup_id.write_text(
        json.dumps(
            {
                "length_unit": "m",
                "box3d": {"min_xyz": [0, 0, 0], "max_xyz": [1, 1, 1]},
                "joints": [
                    {"id": "j1", "shape": "circle", "center": [0.5, 0.5, 0.5], "normal_xyz": [1, 0, 0], "radius": 0.2},
                    {"id": "j1", "shape": "circle", "center": [0.5, 0.5, 0.5], "normal_xyz": [0, 1, 0], "radius": 0.2},
                ],
            }
        ),
        encoding="utf-8",
    )
    assert reader.read(dup_id).status == OperationStatus.FAILED

    # 5. Missing center / invalid dip_deg
    bad_joint = tmp_path / "bad_joint.json"
    bad_joint.write_text(
        json.dumps(
            {
                "length_unit": "m",
                "box3d": {"min_xyz": [0, 0, 0], "max_xyz": [1, 1, 1]},
                "joints": [{"id": "j1", "shape": "circle", "dip_deg": 120.0, "dip_direction_deg": 0.0, "radius": 0.2}],
            }
        ),
        encoding="utf-8",
    )
    assert reader.read(bad_joint).status == OperationStatus.FAILED

    # 6. Non-existent path
    assert reader.read(tmp_path / "does_not_exist.json").status == OperationStatus.FAILED
