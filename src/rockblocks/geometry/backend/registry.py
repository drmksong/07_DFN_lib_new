"""Geometry backend selection and initialization."""

from rockblocks.application.config import RunConfig
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.results import OperationResult
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend


def create_geometry_backend(
    config: RunConfig,
) -> OperationResult[GeometryBackend]:
    name = config.geometry_backend.strip().lower()
    if name == "occt":
        from rockblocks.geometry.backend.occt_carving import (
            create_occt_geometry_backend,
        )
        return create_occt_geometry_backend(config)
    if name == "python":
        return OperationResult.ok(
            PythonGeometryBackend(
                config.tolerances,
                concave_polygons=config.requested_capabilities.concave_polygons,
                coplanar_overlaps=config.requested_capabilities.coplanar_overlaps,
                multi_surface_vertices=config.requested_capabilities.multi_surface_vertices,
                multi_surface_edges=config.requested_capabilities.multi_surface_edges,
                faces_with_holes=config.requested_capabilities.faces_with_holes,
                multiple_shells=config.requested_capabilities.multiple_shells,
                nonmanifold_contacts=config.requested_capabilities.nonmanifold_contacts,
                excavation=config.requested_capabilities.excavation,
                fracture_embedding=config.requested_capabilities.fracture_embedding,
            )
        )
    if name == "native":
        return OperationResult.stop(
            OperationStatus.UNSUPPORTED,
            diagnostics=(
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="geometry.backend.registry",
                    message="NativeGeometryBackend is not implemented in P0",
                ),
            ),
        )
    return OperationResult.stop(
        OperationStatus.FAILED,
        diagnostics=(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="geometry.backend.registry",
                message=f"Unknown geometry backend: {config.geometry_backend}",
            ),
        ),
    )
