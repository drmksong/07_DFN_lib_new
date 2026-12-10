"""Result I/O adapters."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Protocol
from types import MappingProxyType

import numpy as np

from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    RegionSide,
    SharedInterface,
    Shell,
    ValidatedBlockSystem,
)
from rockblocks.domain.embedding import (
    EmbeddedFracturePatch,
    FractureEmbeddingResult,
)
from rockblocks.domain.enums import (
    BoundaryRole,
    FracturePatchRole,
)
from rockblocks.domain.excavation import BlockLineageEntry
from rockblocks.domain.geometry import (
    EllipseRegion,
    LocalFrame,
    PolygonRegion,
)
from rockblocks.domain.ids import (
    BlockId,
    EdgeId,
    FaceId,
    FaceUseId,
    GeometryRef,
    ShellId,
    SourceId,
    SurfaceId,
    TraceId,
    VertexId,
)
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import (
    DirectedEdge,
    EdgeLoop,
    EdgeNetwork,
    FaceArrangement,
    FacePatch,
    FaceUse,
    Vertex,
    VertexTable,
)
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity


@dataclass(frozen=True, slots=True)
class ExportManifest:
    format_name: str
    format_version: str
    model_revision: str
    file_refs: tuple[str, ...]
    limitations: tuple[str, ...]


class ResultWriter(Protocol):
    def write(
        self,
        validated: ValidatedBlockSystem,
        embedding: FractureEmbeddingResult | None,
        destination: Path,
        *,
        lineage: tuple[BlockLineageEntry, ...] | None = None,
    ) -> OperationResult[ExportManifest]:
        ...


class ResultReader(Protocol):
    def read(
        self,
        source: Path,
    ) -> OperationResult[ValidatedBlockSystem]:
        ...


FORMAT_NAME = "rockblocks-json-npz"
FORMAT_VERSION = "p4.v1"


@dataclass(frozen=True, slots=True)
class ImportedResultBundle:
    validated: ValidatedBlockSystem
    embedding: FractureEmbeddingResult | None
    lineage: tuple[BlockLineageEntry, ...]
    manifest: dict[str, object]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _failed(stage: str, code: str, message: str) -> OperationResult:
    return OperationResult.stop(
        OperationStatus.FAILED,
        diagnostics=(
            Diagnostic(
                code=code,
                severity=Severity.ERROR,
                stage=stage,
                message=message,
            ),
        ),
    )


def _safe_mkdir(destination: Path) -> OperationResult[Path] | None:
    if destination.exists():
        return _failed(
            "result_io.writer",
            "INVALID_CONFIGURATION",
            f"Result bundle destination already exists: {destination}",
        )
    try:
        destination.mkdir(parents=False, exist_ok=False)
    except (FileExistsError, OSError) as exc:
        return _failed(
            "result_io.writer",
            "FAILED",
            f"Could not create result bundle destination: {exc}",
        )
    return None


def _atomic_write_json(path: Path, payload: dict[str, object]) -> None:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        indent=2,
    ).encode("utf-8")
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(encoded)
    temporary.replace(path)


def _atomic_write_npz(path: Path, arrays: dict[str, np.ndarray]) -> None:
    import os
    import tempfile

    with tempfile.NamedTemporaryFile(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as stream:
        temporary = Path(stream.name)
        try:
            np.savez(stream, **arrays)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _serialize_source_reference(source: SourceReference) -> dict[str, object]:
    return {
        "source_ids": [str(source_id) for source_id in source.source_ids],
        "parent_object_refs": list(source.parent_object_refs),
    }


def _serialize_surface_region(region) -> dict[str, object]:
    if isinstance(region, PolygonRegion):
        return {
            "type": "polygon",
            "origin_xyz": np.asarray(region.frame.origin_xyz, dtype=np.float64).tolist(),
            "basis_xyz": np.asarray(region.frame.basis_xyz, dtype=np.float64).tolist(),
            "outer_loop_uv": np.asarray(region.outer_loop_uv, dtype=np.float64).tolist(),
            "hole_loops_uv": [
                np.asarray(loop, dtype=np.float64).tolist()
                for loop in region.hole_loops_uv
            ],
            "geometry_ref": (
                str(region.geometry_ref)
                if region.geometry_ref is not None
                else None
            ),
        }
    if isinstance(region, EllipseRegion):
        return {
            "type": "ellipse",
            "origin_xyz": np.asarray(region.frame.origin_xyz, dtype=np.float64).tolist(),
            "basis_xyz": np.asarray(region.frame.basis_xyz, dtype=np.float64).tolist(),
            "semi_major_m": float(region.semi_major_m),
            "semi_minor_m": float(region.semi_minor_m),
            "geometry_ref": (
                str(region.geometry_ref)
                if region.geometry_ref is not None
                else None
            ),
        }
    raise TypeError(f"Unsupported surface region type: {type(region).__name__}")


def _deserialize_surface_region(payload: dict[str, object]):
    frame = LocalFrame(
        origin_xyz=np.asarray(payload["origin_xyz"], dtype=np.float64),
        basis_xyz=np.asarray(payload["basis_xyz"], dtype=np.float64),
    )
    if payload["type"] == "polygon":
        return PolygonRegion(
            frame=frame,
            outer_loop_uv=np.asarray(payload["outer_loop_uv"], dtype=np.float64),
            hole_loops_uv=tuple(
                np.asarray(loop, dtype=np.float64)
                for loop in payload.get("hole_loops_uv", ())
            ),
            geometry_ref=(
                GeometryRef(str(payload["geometry_ref"]))
                if payload.get("geometry_ref") is not None
                else None
            ),
        )
    if payload["type"] == "ellipse":
        return EllipseRegion(
            frame=frame,
            semi_major_m=float(payload["semi_major_m"]),
            semi_minor_m=float(payload["semi_minor_m"]),
            geometry_ref=(
                GeometryRef(str(payload["geometry_ref"]))
                if payload.get("geometry_ref") is not None
                else None
            ),
        )
    raise ValueError(f"Unsupported bundled surface region type: {payload['type']}")


def _serialize_validated(validated: ValidatedBlockSystem) -> dict[str, object]:
    system = validated.candidate_system
    network = system.arrangement.network

    vertices_payload = []
    for vertex in network.vertices.vertices:
        vertices_payload.append(
            {
                "vertex_id": int(vertex.vertex_id),
                "xyz": np.asarray(vertex.xyz, dtype=np.float64).tolist(),
                "incident_surface_ids": [
                    int(surface_id)
                    for surface_id in vertex.incident_surface_ids
                ],
                "incident_trace_ids": [
                    int(trace_id)
                    for trace_id in vertex.incident_trace_ids
                ],
                "geometry_ref": (
                    str(vertex.geometry_ref)
                    if vertex.geometry_ref is not None
                    else None
                ),
            }
        )

    edges_payload = []
    for edge in network.edges:
        edges_payload.append(
            {
                "edge_id": int(edge.edge_id),
                "start_vertex_id": int(edge.start_vertex_id),
                "end_vertex_id": int(edge.end_vertex_id),
                "reverse_edge_id": int(edge.reverse_edge_id),
                "incident_surface_ids": [
                    int(surface_id)
                    for surface_id in edge.incident_surface_ids
                ],
            }
        )

    faces_payload = []
    for face in system.arrangement.faces:
        faces_payload.append(
            {
                "face_id": int(face.face_id),
                "support_surface_ids": [
                    int(surface_id)
                    for surface_id in face.support_surface_ids
                ],
                "outer_loop_edge_ids": [
                    int(edge_id)
                    for edge_id in face.outer_loop.edge_ids
                ],
                "inner_loops": [
                    [int(edge_id) for edge_id in loop.edge_ids]
                    for loop in face.inner_loops
                ],
                "source": _serialize_source_reference(face.source),
            }
        )

    shells_payload = []
    for shell in system.shells:
        shells_payload.append(
            {
                "shell_id": int(shell.shell_id),
                "face_uses": [
                    {
                        "face_use_id": int(face_use.face_use_id),
                        "face_id": int(face_use.face_id),
                        "orientation": int(face_use.orientation),
                    }
                    for face_use in shell.face_uses
                ],
            }
        )

    blocks_payload = [
        {
            "block_id": int(block.block_id),
            "outer_shell_id": int(block.outer_shell_id),
            "cavity_shell_ids": [
                int(shell_id)
                for shell_id in block.cavity_shell_ids
            ],
        }
        for block in system.blocks
    ]

    interfaces_payload = []
    for interface in validated.interfaces:
        interfaces_payload.append(
            {
                "face_id": int(interface.face_id),
                "side_a": {
                    "block_id": (
                        int(interface.side_a.block_id)
                        if interface.side_a.block_id is not None
                        else None
                    ),
                    "exterior_region_ref": interface.side_a.exterior_region_ref,
                },
                "side_b": {
                    "block_id": (
                        int(interface.side_b.block_id)
                        if interface.side_b.block_id is not None
                        else None
                    ),
                    "exterior_region_ref": interface.side_b.exterior_region_ref,
                },
                "boundary_roles": [
                    role.value
                    for role in sorted(
                        interface.boundary_roles,
                        key=lambda item: item.value,
                    )
                ],
                "source_ids": [
                    str(source_id)
                    for source_id in interface.source_ids
                ],
            }
        )

    trace_edges_payload = [
        {
            "trace_id": int(trace_id),
            "edge_ids": [int(edge_id) for edge_id in edge_ids],
        }
        for trace_id, edge_ids in network.trace_edge_ids.items()
    ]

    return {
        "format_name": FORMAT_NAME,
        "format_version": FORMAT_VERSION,
        "model_revision": system.model_revision,
        "candidate": {
            "model_revision": system.model_revision,
            "vertex_table_model_revision": network.vertices.model_revision,
            "edge_network_model_revision": network.model_revision,
            "face_arrangement_model_revision": system.arrangement.model_revision,
            "vertices": vertices_payload,
            "edges": edges_payload,
            "trace_edges": trace_edges_payload,
            "faces": faces_payload,
            "shells": shells_payload,
            "blocks": blocks_payload,
        },
        "interfaces": interfaces_payload,
        "verification": {
            "report_ref": validated.verification_report_ref,
            "profile_id": validated.verification_profile_id,
        },
    }


def _serialize_geometry_arrays(validated: ValidatedBlockSystem) -> dict[str, np.ndarray]:
    system = validated.candidate_system
    network = system.arrangement.network
    vertices = network.vertices.vertices

    vertex_xyz = np.vstack(
        [
            np.asarray(vertex.xyz, dtype=np.float64)
            for vertex in vertices
        ]
    ) if vertices else np.zeros((0, 3), dtype=np.float64)
    vertex_ids = np.asarray(
        [int(vertex.vertex_id) for vertex in vertices],
        dtype=np.int64,
    )
    edge_ids = np.asarray(
        [int(edge.edge_id) for edge in network.edges],
        dtype=np.int64,
    )
    edge_start_ids = np.asarray(
        [int(edge.start_vertex_id) for edge in network.edges],
        dtype=np.int64,
    )
    edge_end_ids = np.asarray(
        [int(edge.end_vertex_id) for edge in network.edges],
        dtype=np.int64,
    )
    edge_reverse_ids = np.asarray(
        [int(edge.reverse_edge_id) for edge in network.edges],
        dtype=np.int64,
    )
    face_ids = np.asarray(
        [int(face.face_id) for face in system.arrangement.faces],
        dtype=np.int64,
    )
    shell_ids = np.asarray(
        [int(shell.shell_id) for shell in system.shells],
        dtype=np.int64,
    )
    block_ids = np.asarray(
        [int(block.block_id) for block in system.blocks],
        dtype=np.int64,
    )

    outer_loop_edge_ids: list[int] = []
    outer_loop_offsets = [0]
    for face in system.arrangement.faces:
        outer_loop_edge_ids.extend(
            int(edge_id)
            for edge_id in face.outer_loop.edge_ids
        )
        outer_loop_offsets.append(len(outer_loop_edge_ids))

    shell_face_use_face_ids: list[int] = []
    shell_face_use_orientations: list[int] = []
    shell_face_use_offsets = [0]
    for shell in system.shells:
        for face_use in shell.face_uses:
            shell_face_use_face_ids.append(int(face_use.face_id))
            shell_face_use_orientations.append(int(face_use.orientation))
        shell_face_use_offsets.append(len(shell_face_use_face_ids))

    return {
        "vertex_xyz": np.asarray(vertex_xyz, dtype=np.float64),
        "vertex_ids": np.asarray(vertex_ids, dtype=np.int64),
        "edge_ids": np.asarray(edge_ids, dtype=np.int64),
        "edge_start_vertex_ids": np.asarray(edge_start_ids, dtype=np.int64),
        "edge_end_vertex_ids": np.asarray(edge_end_ids, dtype=np.int64),
        "edge_reverse_ids": np.asarray(edge_reverse_ids, dtype=np.int64),
        "face_ids": np.asarray(face_ids, dtype=np.int64),
        "outer_loop_edge_ids": np.asarray(outer_loop_edge_ids, dtype=np.int64),
        "outer_loop_offsets": np.asarray(outer_loop_offsets, dtype=np.int64),
        "shell_ids": np.asarray(shell_ids, dtype=np.int64),
        "shell_face_use_face_ids": np.asarray(
            shell_face_use_face_ids,
            dtype=np.int64,
        ),
        "shell_face_use_orientations": np.asarray(
            shell_face_use_orientations,
            dtype=np.int64,
        ),
        "shell_face_use_offsets": np.asarray(
            shell_face_use_offsets,
            dtype=np.int64,
        ),
        "block_ids": np.asarray(block_ids, dtype=np.int64),
    }


def _deserialize_validated(payload: dict[str, object]) -> ValidatedBlockSystem:
    candidate_payload = payload["candidate"]
    candidate_revision = str(candidate_payload["model_revision"])

    vertices = []
    for item in candidate_payload["vertices"]:
        vertices.append(
            Vertex(
                vertex_id=VertexId(int(item["vertex_id"])),
                xyz=np.asarray(item["xyz"], dtype=np.float64),
                incident_surface_ids=tuple(
                    SurfaceId(int(surface_id))
                    for surface_id in item.get("incident_surface_ids", ())
                ),
                incident_trace_ids=tuple(
                    TraceId(int(trace_id))
                    for trace_id in item.get("incident_trace_ids", ())
                ),
                geometry_ref=(
                    GeometryRef(str(item["geometry_ref"]))
                    if item.get("geometry_ref") is not None
                    else None
                ),
            )
        )
    vertex_table = VertexTable(
        vertices=tuple(vertices),
        model_revision=str(
            candidate_payload.get(
                "vertex_table_model_revision",
                candidate_revision,
            )
        ),
    )

    edges = []
    for item in candidate_payload["edges"]:
        edges.append(
            DirectedEdge(
                edge_id=EdgeId(int(item["edge_id"])),
                start_vertex_id=VertexId(int(item["start_vertex_id"])),
                end_vertex_id=VertexId(int(item["end_vertex_id"])),
                reverse_edge_id=EdgeId(int(item["reverse_edge_id"])),
                incident_surface_ids=tuple(
                    SurfaceId(int(surface_id))
                    for surface_id in item.get("incident_surface_ids", ())
                ),
            )
        )

    trace_edges = {
        TraceId(int(item["trace_id"])): tuple(
            EdgeId(int(edge_id))
            for edge_id in item["edge_ids"]
        )
        for item in candidate_payload.get("trace_edges", ())
    }
    network = EdgeNetwork(
        vertices=vertex_table,
        edges=tuple(edges),
        trace_edge_ids=trace_edges,
        model_revision=str(
            candidate_payload.get(
                "edge_network_model_revision",
                candidate_revision,
            )
        ),
    )

    faces = []
    for item in candidate_payload["faces"]:
        faces.append(
            FacePatch(
                face_id=FaceId(int(item["face_id"])),
                support_surface_ids=tuple(
                    SurfaceId(int(surface_id))
                    for surface_id in item["support_surface_ids"]
                ),
                outer_loop=EdgeLoop(
                    edge_ids=tuple(
                        EdgeId(int(edge_id))
                        for edge_id in item["outer_loop_edge_ids"]
                    )
                ),
                inner_loops=tuple(
                    EdgeLoop(
                        edge_ids=tuple(
                            EdgeId(int(edge_id))
                            for edge_id in loop_edge_ids
                        )
                    )
                    for loop_edge_ids in item.get("inner_loops", ())
                ),
                source=SourceReference(
                    source_ids=tuple(
                        SourceId(str(source_id))
                        for source_id in item["source"]["source_ids"]
                    ),
                    parent_object_refs=tuple(
                        item["source"].get("parent_object_refs", ())
                    ),
                ),
            )
        )

    arrangement = FaceArrangement(
        network=network,
        faces=tuple(faces),
        model_revision=str(
            candidate_payload.get(
                "face_arrangement_model_revision",
                candidate_revision,
            )
        ),
    )

    shells = []
    for item in candidate_payload["shells"]:
        shells.append(
            Shell(
                shell_id=ShellId(int(item["shell_id"])),
                face_uses=tuple(
                    FaceUse(
                        face_use_id=FaceUseId(int(face_use["face_use_id"])),
                        face_id=FaceId(int(face_use["face_id"])),
                        orientation=int(face_use["orientation"]),
                    )
                    for face_use in item["face_uses"]
                ),
            )
        )

    blocks = tuple(
        BlockCandidate(
            block_id=BlockId(int(item["block_id"])),
            outer_shell_id=ShellId(int(item["outer_shell_id"])),
            cavity_shell_ids=tuple(
                ShellId(int(shell_id))
                for shell_id in item["cavity_shell_ids"]
            ),
        )
        for item in candidate_payload["blocks"]
    )

    candidate = CandidateBlockSystem(
        arrangement=arrangement,
        shells=tuple(shells),
        blocks=blocks,
        model_revision=candidate_revision,
    )

    interfaces = []
    for item in payload["interfaces"]:
        side_a_payload = item["side_a"]
        side_b_payload = item["side_b"]
        interfaces.append(
            SharedInterface(
                face_id=FaceId(int(item["face_id"])),
                side_a=RegionSide(
                    block_id=(
                        BlockId(int(side_a_payload["block_id"]))
                        if side_a_payload["block_id"] is not None
                        else None
                    ),
                    exterior_region_ref=side_a_payload["exterior_region_ref"],
                ),
                side_b=RegionSide(
                    block_id=(
                        BlockId(int(side_b_payload["block_id"]))
                        if side_b_payload["block_id"] is not None
                        else None
                    ),
                    exterior_region_ref=side_b_payload["exterior_region_ref"],
                ),
                boundary_roles=frozenset(
                    BoundaryRole(str(role))
                    for role in item["boundary_roles"]
                ),
                source_ids=tuple(
                    SourceId(str(source_id))
                    for source_id in item["source_ids"]
                ),
            )
        )

    verification = payload["verification"]
    return ValidatedBlockSystem(
        candidate_system=candidate,
        interfaces=tuple(interfaces),
        verification_report_ref=str(verification["report_ref"]),
        verification_profile_id=str(verification["profile_id"]),
    )


def _serialize_lineage(
    lineage: tuple[BlockLineageEntry, ...],
) -> dict[str, object]:
    return {
        "entries": [
            {
                "parent_block_ids": [
                    int(block_id)
                    for block_id in entry.parent_block_ids
                ],
                "child_block_ids": [
                    int(block_id)
                    for block_id in entry.child_block_ids
                ],
                "change_type": entry.change_type,
            }
            for entry in lineage
        ]
    }


def _deserialize_lineage(payload: dict[str, object]) -> tuple[BlockLineageEntry, ...]:
    return tuple(
        BlockLineageEntry(
            parent_block_ids=tuple(
                BlockId(int(block_id))
                for block_id in item["parent_block_ids"]
            ),
            child_block_ids=tuple(
                BlockId(int(block_id))
                for block_id in item["child_block_ids"]
            ),
            change_type=str(item["change_type"]),
        )
        for item in payload["entries"]
    )


def _serialize_embedding(
    embedding: FractureEmbeddingResult,
) -> dict[str, object]:
    patches = []
    for patch in embedding.patches:
        patches.append(
            {
                "patch_ref": patch.patch_ref,
                "block_id": int(patch.block_id),
                "source_joint_id": str(patch.source_joint_id),
                "region": _serialize_surface_region(patch.region),
                "role": patch.role.value,
                "interface_face_id": (
                    int(patch.interface_face_id)
                    if patch.interface_face_id is not None
                    else None
                ),
            }
        )
    return {
        "model_revision": embedding.model_revision,
        "patches": patches,
        "lower_dimensional_contact_refs": list(
            embedding.lower_dimensional_contact_refs
        ),
    }


def _deserialize_embedding(payload: dict[str, object]) -> FractureEmbeddingResult:
    patches = []
    for item in payload["patches"]:
        patches.append(
            EmbeddedFracturePatch(
                patch_ref=str(item["patch_ref"]),
                block_id=BlockId(int(item["block_id"])),
                source_joint_id=SourceId(str(item["source_joint_id"])),
                region=_deserialize_surface_region(item["region"]),
                role=FracturePatchRole(str(item["role"])),
                interface_face_id=(
                    FaceId(int(item["interface_face_id"]))
                    if item["interface_face_id"] is not None
                    else None
                ),
            )
        )
    return FractureEmbeddingResult(
        model_revision=str(payload["model_revision"]),
        patches=tuple(patches),
        lower_dimensional_contact_refs=tuple(
            str(reference)
            for reference in payload["lower_dimensional_contact_refs"]
        ),
    )


class BundleResultWriter:
    def write(
        self,
        validated: ValidatedBlockSystem,
        embedding: FractureEmbeddingResult | None,
        destination: Path,
        *,
        lineage: tuple[BlockLineageEntry, ...] | None = None,
    ) -> OperationResult[ExportManifest]:
        if validated is None:
            return _failed(
                "result_io.writer",
                "INVALID_CONFIGURATION",
                "ValidatedBlockSystem is required",
            )
        if destination is None:
            return _failed(
                "result_io.writer",
                "INVALID_CONFIGURATION",
                "Result bundle destination must not be None",
            )

        destination = Path(destination)
        try:
            destination.mkdir(parents=True, exist_ok=False)
        except (FileExistsError, OSError) as exc:
            return _failed(
                "result_io.writer",
                "INVALID_CONFIGURATION",
                f"Could not create result bundle destination: {exc}",
            )

        model_revision = validated.candidate_system.model_revision
        optional_sections: list[str] = []
        file_payloads: dict[str, dict[str, object]] = {}

        try:
            model_payload = _serialize_validated(validated)
            model_path = destination / "model.json"
            _atomic_write_json(model_path, model_payload)
            file_payloads["model.json"] = model_payload

            geometry_path = destination / "geometry.npz"
            geometry_arrays = _serialize_geometry_arrays(validated)
            for key, array in geometry_arrays.items():
                candidate = np.asarray(array)
                if candidate.dtype.kind not in {"i", "u", "f"}:
                    return _failed(
                        "result_io.writer",
                        "INVALID_CONFIGURATION",
                        f"Geometry array {key} must have a numeric dtype",
                    )
            _atomic_write_npz(geometry_path, geometry_arrays)

            if embedding is not None:
                embedding_payload = _serialize_embedding(embedding)
                _atomic_write_json(
                    destination / "embedding.json",
                    embedding_payload,
                )
                optional_sections.append("embedding")

            if lineage:
                lineage_payload = _serialize_lineage(tuple(lineage))
                _atomic_write_json(
                    destination / "lineage.json",
                    lineage_payload,
                )
                optional_sections.append("lineage")

            file_refs = ["model.json", "geometry.npz"]
            file_refs.extend(
                f"{section}.json"
                for section in optional_sections
            )
            sha256_by_file = {
                file_ref: _sha256(destination / file_ref)
                for file_ref in file_refs
            }

            manifest_payload: dict[str, object] = {
                "format_name": FORMAT_NAME,
                "format_version": FORMAT_VERSION,
                "model_revision": model_revision,
                "verification_profile_id": validated.verification_profile_id,
                "verification_report_ref": validated.verification_report_ref,
                "file_refs": file_refs,
                "sha256": sha256_by_file,
                "optional_sections": optional_sections,
                "limitations": [
                    "Restored validated systems preserve stored approval metadata",
                    "Reading a bundle is not equivalent to rerunning verification",
                ],
            }
            _atomic_write_json(
                destination / "manifest.json",
                manifest_payload,
            )
        except (OSError, TypeError, ValueError) as exc:
            return _failed(
                "result_io.writer",
                "FAILED",
                f"Could not write result bundle: {exc}",
            )

        return OperationResult.ok(
            ExportManifest(
                format_name=FORMAT_NAME,
                format_version=FORMAT_VERSION,
                model_revision=model_revision,
                file_refs=tuple(["model.json", "geometry.npz", *[
                    f"{section}.json"
                    for section in optional_sections
                ], "manifest.json"]),
                limitations=(
                    "Restored validated systems preserve stored approval metadata",
                    "Reading a bundle is not equivalent to rerunning verification",
                ),
            )
        )


class BundleResultReader:
    def read_bundle(
        self,
        source: Path,
    ) -> OperationResult[ImportedResultBundle]:
        source = Path(source)
        if not source.exists():
            return _failed(
                "result_io.reader",
                "FAILED",
                f"Result bundle does not exist: {source}",
            )
        if not source.is_dir():
            return _failed(
                "result_io.reader",
                "FAILED",
                f"Result bundle source must be a directory: {source}",
            )

        manifest_path = source / "manifest.json"
        model_path = source / "model.json"
        geometry_path = source / "geometry.npz"
        if not manifest_path.is_file():
            return _failed(
                "result_io.reader",
                "FAILED",
                "Result bundle is missing manifest.json",
            )
        if not model_path.is_file():
            return _failed(
                "result_io.reader",
                "FAILED",
                "Result bundle is missing model.json",
            )
        if not geometry_path.is_file():
            return _failed(
                "result_io.reader",
                "FAILED",
                "Result bundle is missing geometry.npz",
            )

        try:
            manifest_payload = json.loads(
                manifest_path.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            return _failed(
                "result_io.reader",
                "FAILED",
                f"Could not read result bundle manifest: {exc}",
            )

        if manifest_payload.get("format_name") != FORMAT_NAME:
            return _failed(
                "result_io.reader",
                "FORMAT_MISMATCH",
                "Result bundle format_name is unsupported",
            )
        if manifest_payload.get("format_version") != FORMAT_VERSION:
            return _failed(
                "result_io.reader",
                "FORMAT_MISMATCH",
                "Result bundle format_version is unsupported",
            )

        sha256_by_file = manifest_payload.get("sha256")
        if not isinstance(sha256_by_file, dict):
            return _failed(
                "result_io.reader",
                "FAILED",
                "Result bundle manifest is missing sha256 checksums",
            )

        required_files = [
            "model.json",
            "geometry.npz",
            *[
                f"{section}.json"
                for section in manifest_payload.get("optional_sections", ())
            ],
        ]
        for file_ref in required_files:
            file_path = source / file_ref
            if not file_path.is_file():
                return _failed(
                    "result_io.reader",
                    "FAILED",
                    f"Result bundle is missing {file_ref}",
                )
            expected = sha256_by_file.get(file_ref)
            if not isinstance(expected, str):
                return _failed(
                    "result_io.reader",
                    "FAILED",
                    f"Result bundle manifest is missing checksum for {file_ref}",
                )
            if _sha256(file_path) != expected:
                return _failed(
                    "result_io.reader",
                    "CHECKSUM_MISMATCH",
                    f"SHA-256 checksum mismatch for {file_ref}",
                )

        try:
            model_payload = json.loads(
                model_path.read_text(encoding="utf-8")
            )
            if model_payload.get("format_name") != FORMAT_NAME:
                return _failed(
                    "result_io.reader",
                    "FORMAT_MISMATCH",
                    "Bundled model format_name is unsupported",
                )
            if model_payload.get("format_version") != FORMAT_VERSION:
                return _failed(
                    "result_io.reader",
                    "FORMAT_MISMATCH",
                    "Bundled model format_version is unsupported",
                )
            if (
                model_payload.get("model_revision")
                != manifest_payload.get("model_revision")
            ):
                return _failed(
                    "result_io.reader",
                    "REVISION_MISMATCH",
                    "Bundled model revision differs from manifest revision",
                )

            validated = _deserialize_validated(model_payload)

            with np.load(
                geometry_path,
                allow_pickle=False,
            ) as arrays:
                required_arrays = {
                    "vertex_xyz",
                    "vertex_ids",
                    "edge_ids",
                    "edge_start_vertex_ids",
                    "edge_end_vertex_ids",
                    "edge_reverse_ids",
                    "face_ids",
                    "shell_ids",
                    "block_ids",
                }
                missing_arrays = sorted(
                    required_arrays.difference(set(arrays.files))
                )
                if missing_arrays:
                    return _failed(
                        "result_io.reader",
                        "FAILED",
                        "Bundled geometry NPZ is missing required arrays",
                    )
                for key in arrays.files:
                    dtype = arrays[key].dtype
                    if dtype.kind not in {"i", "u", "f"}:
                        return _failed(
                            "result_io.reader",
                            "FAILED",
                            f"Bundled geometry array {key} has unsupported dtype",
                        )

                np.asarray(arrays["vertex_xyz"], dtype=np.float64)

            embedding = None
            if "embedding" in manifest_payload.get("optional_sections", ()):
                embedding_payload = json.loads(
                    (source / "embedding.json").read_text(encoding="utf-8")
                )
                embedding = _deserialize_embedding(embedding_payload)

            lineage = ()
            if "lineage" in manifest_payload.get("optional_sections", ()):
                lineage_payload = json.loads(
                    (source / "lineage.json").read_text(encoding="utf-8")
                )
                lineage = _deserialize_lineage(lineage_payload)
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            return _failed(
                "result_io.reader",
                "FAILED",
                f"Could not restore result bundle: {exc}",
            )

        return OperationResult.ok(
            ImportedResultBundle(
                validated=validated,
                embedding=embedding,
                lineage=lineage,
                manifest=manifest_payload,
            )
        )

    def read(
        self,
        source: Path,
    ) -> OperationResult[ValidatedBlockSystem]:
        result = self.read_bundle(source)
        if not result.is_success or result.value is None:
            return OperationResult.stop(
                result.status,
                diagnostics=result.diagnostics,
                artifact_refs=result.artifact_refs,
            )
        return OperationResult.ok(
            result.value.validated,
            diagnostics=result.diagnostics,
            artifact_refs=result.artifact_refs,
        )
