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
    if name == "python":
        return OperationResult.ok(
            PythonGeometryBackend(
                config.tolerances,
                coplanar_overlaps=config.requested_capabilities.coplanar_overlaps,
                multi_surface_vertices=config.requested_capabilities.multi_surface_vertices,
                multi_surface_edges=config.requested_capabilities.multi_surface_edges,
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
