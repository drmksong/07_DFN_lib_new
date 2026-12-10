"""Independent P4-04 system verification tests for ResultWriter / ResultReader and Gate F."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from rockblocks import (
    BundleResultReader,
    BundleResultWriter,
    ExportManifest,
    excavate_and_validate,
    export_result_bundle,
    import_result_bundle,
    reconstruct,
)
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceBoundaryFace, SourceJoint, SourceModel, SourceSolid
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p4_config(*, fracture_embedding: bool = True, multiple_shells: bool = True):
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            excavation=True,
            fracture_embedding=fracture_embedding,
            multiple_shells=multiple_shells,
            concave_polygons=True,
            faces_with_holes=True,
        ),
    )


def _x_joint(source_id: str, x: float) -> SourceJoint:
    frame = LocalFrame(
        origin_xyz=np.array([x, 0.5, 0.5], dtype=float),
        basis_xyz=np.array(
            [
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
            ],
            dtype=float,
        ),
    )
    loop = np.array([[-2.0, -2.0], [2.0, -2.0], [2.0, 2.0], [-2.0, 2.0]], dtype=float)
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(frame=frame, outer_loop_uv=loop),
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_p4_04_roundtrip_without_optional_sections(tmp_path: Path) -> None:
    cfg = _p4_config(fracture_embedding=False, multiple_shells=False)
    solid = reference_case("T01").solid
    source = SourceModel(solid=solid, joints=(_x_joint("J1", 0.5),), length_unit="m", metadata={})
    rec = reconstruct(source, cfg, output_directory=tmp_path / "rec")
    assert rec.status == OperationStatus.SUCCESS
    assert rec.validated_system is not None

    bundle_dir = tmp_path / "bundle_minimal"
    exported = export_result_bundle(rec.validated_system, destination=bundle_dir)
    assert exported.status == OperationStatus.SUCCESS
    assert isinstance(exported.value, ExportManifest)
    assert exported.value.format_name == "rockblocks-json-npz"
    assert exported.value.format_version == "p4.v1"
    assert (bundle_dir / "manifest.json").is_file()
    assert (bundle_dir / "model.json").is_file()
    assert (bundle_dir / "geometry.npz").is_file()
    assert not (bundle_dir / "embedding.json").exists()
    assert not (bundle_dir / "lineage.json").exists()

    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["optional_sections"] == []
    assert manifest["sha256"]["model.json"] == _sha256(bundle_dir / "model.json")
    assert manifest["sha256"]["geometry.npz"] == _sha256(bundle_dir / "geometry.npz")
    assert "Reading a bundle is not equivalent to rerunning verification" in manifest["limitations"]

    imported = import_result_bundle(bundle_dir)
    assert imported.status == OperationStatus.SUCCESS
    restored = imported.value
    assert restored is not None
    orig = rec.validated_system
    assert restored.candidate_system.model_revision == orig.candidate_system.model_revision
    assert restored.verification_profile_id == orig.verification_profile_id
    assert restored.verification_report_ref == orig.verification_report_ref
    assert len(restored.candidate_system.blocks) == len(orig.candidate_system.blocks) == 2
    assert len(restored.interfaces) == len(orig.interfaces)

    orig_xyz = np.array([v.xyz for v in orig.candidate_system.arrangement.network.vertices.vertices])
    restored_xyz = np.array([v.xyz for v in restored.candidate_system.arrangement.network.vertices.vertices])
    assert np.allclose(orig_xyz, restored_xyz, atol=0.0)

    bundle_res = BundleResultReader().read_bundle(bundle_dir)
    assert bundle_res.status == OperationStatus.SUCCESS
    assert bundle_res.value is not None
    assert bundle_res.value.embedding is None
    assert bundle_res.value.lineage == ()


def test_p4_04_roundtrip_post_excavation_with_embedding_and_lineage(tmp_path: Path) -> None:
    cfg = _p4_config(fracture_embedding=True, multiple_shells=True)
    solid = reference_case("T01").solid
    j_through = _x_joint("J_THROUGH", 0.5)
    j_int = SourceJoint(
        source_id=SourceId("J_INT"),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.2, 0.5, 0.5], dtype=float),
                basis_xyz=np.array(
                    [
                        [0.0, 0.0, 1.0],
                        [1.0, 0.0, 0.0],
                        [0.0, 1.0, 0.0],
                    ],
                    dtype=float,
                ),
            ),
            outer_loop_uv=np.array([[-0.3, -0.3], [0.3, -0.3], [0.3, 0.3], [-0.3, 0.3]], dtype=float),
        ),
    )
    source = SourceModel(solid=solid, joints=(j_through, j_int), length_unit="m", metadata={})
    rec = reconstruct(source, cfg, output_directory=tmp_path / "rec")
    assert rec.status == OperationStatus.SUCCESS
    assert rec.validated_system is not None and rec.working_model is not None

    tunnel = tunnel_profile_to_solid(radius=0.15, n_sides=12, length=0.4, axis="y", center=(0.5, 0.2, 0.5))
    exc = excavate_and_validate(
        rec.validated_system,
        ExcavationRequest(stage_id="stage_01", excavation_solid=tunnel, length_unit="m"),
        cfg,
        rec.working_model,
        output_directory=tmp_path / "exc",
        source=source,
        embed_fractures_after=True,
    )
    assert exc.status == OperationStatus.SUCCESS
    assert exc.value is not None and exc.value.embedding is not None

    bundle_dir = tmp_path / "bundle_full"
    exported = export_result_bundle(
        exc.value.validated_system,
        exc.value.embedding,
        bundle_dir,
        lineage=exc.value.lineage,
    )
    assert exported.status == OperationStatus.SUCCESS
    assert (bundle_dir / "embedding.json").is_file()
    assert (bundle_dir / "lineage.json").is_file()

    bundle_res = BundleResultReader().read_bundle(bundle_dir)
    assert bundle_res.status == OperationStatus.SUCCESS
    assert bundle_res.value is not None
    restored = bundle_res.value
    assert restored.validated.candidate_system.model_revision == exc.value.validated_system.candidate_system.model_revision
    assert restored.lineage == exc.value.lineage
    assert restored.embedding is not None
    assert restored.embedding.model_revision == exc.value.embedding.model_revision
    assert len(restored.embedding.patches) == len(exc.value.embedding.patches)
    assert [
        (p.patch_ref, int(p.block_id), str(p.source_joint_id), p.role)
        for p in restored.embedding.patches
    ] == [
        (p.patch_ref, int(p.block_id), str(p.source_joint_id), p.role)
        for p in exc.value.embedding.patches
    ]
    assert restored.embedding.lower_dimensional_contact_refs == exc.value.embedding.lower_dimensional_contact_refs


def test_p4_04_rejects_tampered_missing_and_incompatible_bundles(tmp_path: Path) -> None:
    cfg = _p4_config(fracture_embedding=True, multiple_shells=True)
    solid = reference_case("T01").solid
    j_through = _x_joint("J_THROUGH", 0.5)
    source = SourceModel(solid=solid, joints=(j_through,), length_unit="m", metadata={})
    rec = reconstruct(source, cfg, output_directory=tmp_path / "rec")
    assert rec.status == OperationStatus.SUCCESS
    assert rec.validated_system is not None and rec.working_model is not None

    tunnel = tunnel_profile_to_solid(radius=0.15, n_sides=12, length=0.4, axis="y", center=(0.5, 0.2, 0.5))
    exc = excavate_and_validate(
        rec.validated_system,
        ExcavationRequest(stage_id="stage_01", excavation_solid=tunnel, length_unit="m"),
        cfg,
        rec.working_model,
        output_directory=tmp_path / "exc",
        source=source,
        embed_fractures_after=True,
    )
    assert exc.status == OperationStatus.SUCCESS
    assert exc.value is not None

    def _fresh_bundle(name: str) -> Path:
        bdir = tmp_path / name
        res = BundleResultWriter().write(
            exc.value.validated_system,
            exc.value.embedding,
            bdir,
            lineage=exc.value.lineage,
        )
        assert res.status == OperationStatus.SUCCESS
        return bdir

    # 1. Existing destination rejected
    existing = _fresh_bundle("existing")
    dup = BundleResultWriter().write(exc.value.validated_system, None, existing)
    assert dup.status == OperationStatus.FAILED

    # 2. Tampered model.json rejected with CHECKSUM_MISMATCH
    b_model = _fresh_bundle("tamper_model")
    (b_model / "model.json").write_text(
        (b_model / "model.json").read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )
    res_model = import_result_bundle(b_model)
    assert res_model.status == OperationStatus.FAILED
    assert any(d.code == "CHECKSUM_MISMATCH" for d in res_model.diagnostics)

    # 3. Tampered geometry.npz rejected with CHECKSUM_MISMATCH
    b_npz = _fresh_bundle("tamper_npz")
    (b_npz / "geometry.npz").write_bytes((b_npz / "geometry.npz").read_bytes() + b"\x00")
    res_npz = import_result_bundle(b_npz)
    assert res_npz.status == OperationStatus.FAILED
    assert any(d.code == "CHECKSUM_MISMATCH" for d in res_npz.diagnostics)

    # 4. Tampered optional embedding.json rejected with CHECKSUM_MISMATCH
    b_emb = _fresh_bundle("tamper_emb")
    (b_emb / "embedding.json").write_text("{}", encoding="utf-8")
    res_emb = import_result_bundle(b_emb)
    assert res_emb.status == OperationStatus.FAILED
    assert any(d.code == "CHECKSUM_MISMATCH" for d in res_emb.diagnostics)

    # 5. Unsupported schema format_version rejected with FORMAT_MISMATCH
    b_ver = _fresh_bundle("bad_version")
    manifest = json.loads((b_ver / "manifest.json").read_text(encoding="utf-8"))
    manifest["format_version"] = "p4.v999"
    (b_ver / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    res_ver = import_result_bundle(b_ver)
    assert res_ver.status == OperationStatus.FAILED
    assert any(d.code == "FORMAT_MISMATCH" for d in res_ver.diagnostics)

    # 6. Missing required file rejected
    b_miss = _fresh_bundle("missing_npz")
    (b_miss / "geometry.npz").unlink()
    res_miss = import_result_bundle(b_miss)
    assert res_miss.status == OperationStatus.FAILED

    # 7. Missing required array inside geometry.npz (even with updated checksum) rejected
    b_arr = _fresh_bundle("missing_array")
    with np.load(b_arr / "geometry.npz", allow_pickle=False) as loaded:
        trimmed = {k: loaded[k] for k in loaded.files if k != "block_ids"}
    np.savez(b_arr / "geometry.npz", **trimmed)
    manifest_arr = json.loads((b_arr / "manifest.json").read_text(encoding="utf-8"))
    manifest_arr["sha256"]["geometry.npz"] = _sha256(b_arr / "geometry.npz")
    (b_arr / "manifest.json").write_text(json.dumps(manifest_arr), encoding="utf-8")
    res_arr = import_result_bundle(b_arr)
    assert res_arr.status == OperationStatus.FAILED

    # 8. Non-existent directory rejected
    res_none = import_result_bundle(tmp_path / "does_not_exist")
    assert res_none.status == OperationStatus.FAILED
