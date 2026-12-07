from pathlib import Path

import numpy as np
import pytest
import json

from rockblocks.api.public import embed_fractures, excavate, reconstruct, verify
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.source import (
    SourceBoundaryFace,
    SourceModel,
    SourceSolid,
)
from tests.fixtures.builders import p0_config

pytestmark = [pytest.mark.integration, pytest.mark.p0]


def source_cube() -> SourceModel:
    unit_basis = np.eye(3)
    square = np.array(
        [
            [0.0, 0.0],
            [1.0, 0.0],
            [1.0, 1.0],
            [0.0, 1.0],
        ]
    )
    faces = (
        (0.0, 0.0, 0.0, 0),
        (0.0, 0.0, 1.0, 1),
        (0.0, 0.0, 0.0, 2),
        (0.0, 1.0, 0.0, 3),
        (0.0, 0.0, 0.0, 4),
        (1.0, 0.0, 0.0, 5),
    )
    boundary_faces = tuple(
        SourceBoundaryFace(
            source_id=SourceId(f"face-{index}"),
            region=PolygonRegion(
                frame=LocalFrame(
                    origin_xyz=np.array([x, y, z]),
                    basis_xyz=unit_basis,
                ),
                outer_loop_uv=square,
            ),
        )
        for index, (x, y, z, _) in enumerate(faces)
    )
    return SourceModel(
        solid=SourceSolid(boundary_faces=boundary_faces),
        joints=(),
        length_unit="m",
        metadata={},
    )


def test_public_reconstruct_writes_manifest_and_stops_safely(tmp_path) -> None:
    output_directory = tmp_path / "run"
    result = reconstruct(
        source_cube(),
        p0_config(),
        output_directory=output_directory,
    )

    assert (output_directory / "manifest.json").exists()
    assert result.status != OperationStatus.SUCCESS or result.validated_system is not None


def test_public_output_directory_is_not_overwritten(tmp_path) -> None:
    output_directory = tmp_path / "run"
    output_directory.mkdir()

    with pytest.raises(FileExistsError):
        reconstruct(
            source_cube(),
            p0_config(),
            output_directory=output_directory,
        )


def test_public_reconstruct_manifest_contract(tmp_path) -> None:
    output_directory = tmp_path / "run"
    result = reconstruct(
        source_cube(),
        p0_config(),
        output_directory=output_directory,
    )
    manifest = json.loads(
        (output_directory / "manifest.json").read_text(
            encoding="utf-8",
        )
    )
    assert manifest["artifact_schema_version"] == "p0.v1"
    assert manifest["run_id"]
    assert manifest["run_manifest_ref"] == "manifest.json"
    assert result.status.value == manifest["final_status"]


def test_p0_extension_apis_are_explicitly_unsupported(tmp_path) -> None:
    assert embed_fractures(
        source=None,
        working=None,
        validated=None,
        config=p0_config(),
        output_directory=tmp_path / "embed",
    ).status == OperationStatus.UNSUPPORTED
    assert excavate(
        validated=None,
        request=None,
        config=p0_config(),
        output_directory=tmp_path / "excavate",
    ).status == OperationStatus.UNSUPPORTED
