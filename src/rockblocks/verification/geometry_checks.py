"""Geometry checks."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, Severity
from rockblocks.domain.verification import CheckResult
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend


def check_geometric_incidence(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    del backend
    if system.model_revision != working.model_revision:
        return CheckResult(
            check_id="geometry.incidence",
            status=CheckStatus.FAIL,
            method="revision consistency",
            diagnostics=(
                Diagnostic(
                    code="REVISION_MISMATCH",
                    severity=Severity.ERROR,
                    stage="verification.geometry_checks",
                    message="Candidate and working revisions differ",
                ),
            ),
        )
    tolerance = context.config.tolerances.position_residual_m
    vertices = {
        vertex.vertex_id: vertex.xyz
        for vertex in system.arrangement.network.vertices.vertices
    }
    for edge in system.arrangement.network.edges:
        if (
            edge.start_vertex_id not in vertices
            or edge.end_vertex_id not in vertices
            or float(
                np.linalg.norm(
                    vertices[edge.end_vertex_id] - vertices[edge.start_vertex_id]
                )
            ) <= tolerance
        ):
            return CheckResult(
                check_id="geometry.incidence",
                status=CheckStatus.FAIL,
                method="edge endpoint and length validation",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Edge has invalid or degenerate endpoint references",
                    ),
                ),
            )
    for face in system.arrangement.faces:
        if len(face.outer_loop.edge_ids) < 3:
            return CheckResult(
                check_id="geometry.incidence",
                status=CheckStatus.FAIL,
                method="face edge reference validation",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Face has fewer than three boundary edges",
                    ),
                ),
            )
    return CheckResult(
        check_id="geometry.incidence",
        status=CheckStatus.PASS,
        method="P0 edge references and positive lengths",
    )


def check_self_intersections(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    del context, backend
    vertices = {
        vertex.vertex_id: vertex.xyz
        for vertex in system.arrangement.network.vertices.vertices
    }
    edges = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }
    triangles_by_face: dict[int, list[tuple[np.ndarray, np.ndarray, np.ndarray]]] = {}
    vertices_by_face: dict[int, set[int]] = {}
    for face in system.arrangement.faces:
        edge_ids = list(face.outer_loop.edge_ids)
        if len(set(edge_ids)) != len(edge_ids):
            return CheckResult(
                check_id="geometry.self_intersections",
                status=CheckStatus.FAIL,
                method="face loop repeated-edge detection",
                diagnostics=(
                    Diagnostic(
                        code="SELF_INTERSECTION",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Face loop repeats an edge",
                    ),
                ),
            )
        polygon = []
        face_vertices = set()
        for edge_id in edge_ids:
            edge = edges.get(edge_id)
            if edge is None:
                continue
            polygon.append(vertices[edge.start_vertex_id])
            face_vertices.add(int(edge.start_vertex_id))
            face_vertices.add(int(edge.end_vertex_id))
        triangles = [
            (polygon[0], polygon[index], polygon[index + 1])
            for index in range(1, len(polygon) - 1)
        ]
        triangles_by_face[int(face.face_id)] = triangles
        vertices_by_face[int(face.face_id)] = face_vertices

    face_ids = sorted(triangles_by_face)
    for first_index, first_id in enumerate(face_ids):
        for second_id in face_ids[first_index + 1 :]:
            if vertices_by_face[first_id] & vertices_by_face[second_id]:
                continue
            for first_triangle in triangles_by_face[first_id]:
                for second_triangle in triangles_by_face[second_id]:
                    if _triangles_intersect(
                        first_triangle,
                        second_triangle,
                    ):
                        return CheckResult(
                            check_id="geometry.self_intersections",
                            status=CheckStatus.FAIL,
                            method="non-adjacent face triangle intersection",
                            diagnostics=(
                                Diagnostic(
                                    code="SELF_INTERSECTION",
                                    severity=Severity.ERROR,
                                    stage="verification.geometry_checks",
                                    message="Non-adjacent shell triangles intersect",
                                ),
                            ),
                        )
    return CheckResult(
        check_id="geometry.self_intersections",
        status=CheckStatus.PASS,
        method="P0 loop and non-adjacent triangle intersection checks",
    )


def _point_in_triangle_3d(
    point: np.ndarray,
    triangle: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> bool:
    first, second, third = triangle
    normal = np.cross(second - first, third - first)
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm == 0.0:
        return False
    normal /= normal_norm
    if abs(float(np.dot(point - first, normal))) > 1e-10:
        return False
    tolerance = 1e-12
    return (
        float(np.dot(np.cross(second - first, point - first), normal)) >= -tolerance
        and float(np.dot(np.cross(third - second, point - second), normal)) >= -tolerance
        and float(np.dot(np.cross(first - third, point - third), normal)) >= -tolerance
    )


def _triangles_intersect(
    first: tuple[np.ndarray, np.ndarray, np.ndarray],
    second: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> bool:
    first_normal = np.cross(first[1] - first[0], first[2] - first[0])
    second_normal = np.cross(second[1] - second[0], second[2] - second[0])
    for triangle_a, triangle_b, normal in (
        (first, second, second_normal),
        (second, first, first_normal),
    ):
        for start, end in (
            (triangle_a[0], triangle_a[1]),
            (triangle_a[1], triangle_a[2]),
            (triangle_a[2], triangle_a[0]),
        ):
            denominator = float(np.dot(end - start, normal))
            if abs(denominator) <= 1e-12:
                continue
            parameter = float(
                np.dot(triangle_b[0] - start, normal) / denominator
            )
            if 0.0 <= parameter <= 1.0:
                point = start + parameter * (end - start)
                if _point_in_triangle_3d(point, triangle_b):
                    return True
    return False
