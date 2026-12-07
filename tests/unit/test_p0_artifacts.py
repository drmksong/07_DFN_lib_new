import json

import numpy as np
import pytest

from rockblocks.observability.artifacts import FileArtifactStore

pytestmark = [pytest.mark.unit, pytest.mark.p0]


def test_file_artifact_store_rejects_path_escape(tmp_path) -> None:
    store = FileArtifactStore(tmp_path / "run")

    with pytest.raises(ValueError):
        store.write_json("../outside.json", {})


def test_file_artifact_store_json_and_npz_contract(tmp_path) -> None:
    store = FileArtifactStore(tmp_path / "run")
    json_ref = store.write_json(
        "checkpoints/stage.json",
        {
            "count": 2,
            "flag": True,
        },
    )
    array_ref = store.write_arrays(
        "checkpoints/stage.npz",
        {
            "points": np.array([[1.0, 2.0, 3.0]], dtype=np.float64),
            "indices": np.array([0, 1], dtype=np.int64),
        },
    )

    payload = json.loads((tmp_path / "run" / json_ref).read_text())
    assert payload["artifact_schema_version"] == "p0.v1"
    with np.load(tmp_path / "run" / array_ref, allow_pickle=False) as arrays:
        assert arrays["points"].dtype == np.float64
        assert arrays["indices"].dtype == np.int64


def test_file_artifact_store_rejects_nonfinite_and_object_arrays(
    tmp_path,
) -> None:
    store = FileArtifactStore(tmp_path / "run")

    with pytest.raises(ValueError):
        store.write_json("nan.json", {"value": float("nan")})
    with pytest.raises(TypeError):
        store.write_arrays(
            "objects.npz",
            {
                "values": np.array([{"a": 1}], dtype=object),
            },
        )


def test_file_artifact_store_rejects_existing_root(tmp_path) -> None:
    root = tmp_path / "run"
    root.mkdir()
    with pytest.raises(FileExistsError):
        FileArtifactStore(root)
