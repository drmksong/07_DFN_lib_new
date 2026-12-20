"""Deterministic P0 block and shell tracing."""

import math
from typing import Mapping

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import Shell
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import BoundaryRole, OperationStatus, Severity
from rockblocks.domain.ids import EdgeId, FaceId, FaceUseId, ShellId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import EdgeNetwork, FacePatch, FaceUse
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.reconstruction.face_cleanup import FaceCleanupResult
from rockblocks.reconstruction.shell_grouping import _point_inside_original_solid


def _norm_zero(value: float) -> float:
    normalized = float(value)
    return 0.0 if normalized == 0.0 else normalized


def _uses_quantized_keys(arrangement, grid_size_m: float) -> bool:
    if grid_size_m <= 0.0:
        return False
    if 1.0 / grid_size_m > float(2**52):
        return False
    return all(
        abs(float(coordinate)) / grid_size_m <= float(2**52)
        for vertex in arrangement.network.vertices.vertices
        for coordinate in vertex.xyz
    )


def _coordinate_key(
    value: np.ndarray,
    grid_size_m: float,
    *,
    use_quantized: bool,
) -> tuple:
    raw = tuple(_norm_zero(component) for component in value)
    if not use_quantized:
        return raw
    quantized = tuple(
        int(math.floor(component / grid_size_m + 0.5))
        for component in raw
    )
    return quantized, raw


def _sequence_key(
    points: tuple[np.ndarray, ...] | list[np.ndarray],
    grid_size_m: float,
    *,
    use_quantized: bool,
) -> tuple:
    coordinate_keys = tuple(
        _coordinate_key(
            point,
            grid_size_m,
            use_quantized=use_quantized,
        )
        for point in points
    )
    if not use_quantized:
        return coordinate_keys
    return (
        tuple(key[0] for key in coordinate_keys),
        tuple(key[1] for key in coordinate_keys),
    )


_ARRANGEMENT_CACHE: tuple[object, dict, dict, dict] | None = None


def _arrangement_lookup(arrangement) -> tuple[dict, dict, dict]:
    global _ARRANGEMENT_CACHE
    cached = _ARRANGEMENT_CACHE
    if cached is not None and cached[0] is arrangement:
        return cached[1], cached[2], cached[3]
    face_by_id = {face.face_id: face for face in arrangement.faces}
    edge_by_id = {edge.edge_id: edge for edge in arrangement.network.edges}
    vertex_by_id = {
        vertex.vertex_id: vertex.xyz
        for vertex in arrangement.network.vertices.vertices
    }
    _ARRANGEMENT_CACHE = (arrangement, face_by_id, edge_by_id, vertex_by_id)
    return face_by_id, edge_by_id, vertex_by_id


class EdgeCancellationBucket:
    def __init__(self, network: EdgeNetwork, allow_multi_pair: bool = False) -> None:
        self.network = network
        self._allow_multi_pair = allow_multi_pair
        self._edge_by_id = {edge.edge_id: edge for edge in network.edges}
        self._used_face_uses: set[tuple[FaceId, int]] = set()
        self._pos_sources: dict[EdgeId, list[FaceUse]] = {}
        self._neg_sources: dict[EdgeId, list[FaceUse]] = {}
        self._balance: dict[EdgeId, int] = {}

    def _base_edge_id(self, edge_id: EdgeId) -> EdgeId | None:
        edge = self._edge_by_id.get(edge_id)
        if edge is None:
            return None
        return EdgeId(min(int(edge_id), int(edge.reverse_edge_id)))

    def add_face_use(
        self,
        face_use: FaceUse,
        arrangement,
    ) -> OperationResult[None]:
        face_by_id, _, _ = _arrangement_lookup(arrangement)
        face = face_by_id.get(face_use.face_id)
        if face is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="reconstruction.edge_cancellation",
                        message="Face use references an unknown face",
                    ),
                ),
            )

        use_key = (face_use.face_id, face_use.orientation)
        if use_key in self._used_face_uses:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="reconstruction.edge_cancellation",
                        message="Duplicate FaceUse added to edge cancellation bucket",
                    ),
                ),
            )

        pending_entries: list[tuple[EdgeId, int]] = []
        seen_in_face: dict[EdgeId, set[int]] = {}
        for edge_id in face.outer_loop.edge_ids:
            base_id = self._base_edge_id(edge_id)
            if base_id is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="reconstruction.edge_cancellation",
                            message=f"Face references an unknown edge: {int(edge_id)}",
                        ),
                    ),
                )
            sign = face_use.orientation
            if int(edge_id) != int(base_id):
                sign = -sign

            same_bucket = (
                self._pos_sources.get(base_id, ())
                if sign > 0
                else self._neg_sources.get(base_id, ())
            )
            opp_bucket = (
                self._neg_sources.get(base_id, ())
                if sign > 0
                else self._pos_sources.get(base_id, ())
            )
            in_face_signs = seen_in_face.setdefault(base_id, set())

            if self._allow_multi_pair:
                if sign in in_face_signs:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="reconstruction.edge_cancellation",
                                message="Duplicate same-direction edge use detected",
                            ),
                        ),
                    )
            elif same_bucket or sign in in_face_signs:
                if opp_bucket or (-sign) in in_face_signs:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                severity=Severity.WARNING,
                                stage="reconstruction.edge_cancellation",
                                message="Non-manifold multi-face use along directed edge is unsupported in P0",
                            ),
                        ),
                    )
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="reconstruction.edge_cancellation",
                            message="Duplicate same-direction edge use detected",
                        ),
                    ),
                )

            in_face_signs.add(sign)
            pending_entries.append((base_id, sign))

        self._used_face_uses.add(use_key)
        for base_id, sign in pending_entries:
            self._balance[base_id] = self._balance.get(base_id, 0) + sign
            if sign > 0:
                self._pos_sources.setdefault(base_id, []).append(face_use)
            else:
                self._neg_sources.setdefault(base_id, []).append(face_use)

        return OperationResult.ok(None)

    def unmatched_uses(self) -> Mapping[EdgeId, int]:
        return {
            edge_id: balance
            for edge_id, balance in self._balance.items()
            if balance != 0
        }

    def is_empty(self) -> bool:
        if self.unmatched_uses():
            return False
        all_edges = set(self._pos_sources) | set(self._neg_sources)
        if self._allow_multi_pair:
            return all(
                len(self._pos_sources.get(edge_id, ())) >= 1
                and len(self._neg_sources.get(edge_id, ())) >= 1
                for edge_id in all_edges
            )
        return all(
            len(self._pos_sources.get(edge_id, ())) == 1
            and len(self._neg_sources.get(edge_id, ())) == 1
            for edge_id in all_edges
        )

    def sources(self, edge_id: EdgeId) -> tuple[tuple[FaceUse, int], ...]:
        pos = tuple((fu, 1) for fu in self._pos_sources.get(edge_id, ()))
        neg = tuple((fu, -1) for fu in self._neg_sources.get(edge_id, ()))
        return pos + neg

    def unmatched_source(self, edge_id: EdgeId) -> FaceUse | None:
        balance = self._balance.get(edge_id, 0)
        if balance > 0:
            sources = self._pos_sources.get(edge_id, ())
            return sources[-1] if sources else None
        if balance < 0:
            sources = self._neg_sources.get(edge_id, ())
            return sources[-1] if sources else None
        return None


class BlockTracer:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    @staticmethod
    def _oriented_edge_ids(
        face_use: FaceUse,
        arrangement,
    ) -> tuple[EdgeId, ...]:
        face_by_id, edge_by_id, _ = _arrangement_lookup(arrangement)
        face = face_by_id.get(face_use.face_id)
        if face is None:
            return ()
        if face_use.orientation == 1:
            return tuple(face.outer_loop.edge_ids)

        return tuple(
            edge_by_id[edge_id].reverse_edge_id
            for edge_id in reversed(face.outer_loop.edge_ids)
        )

    @staticmethod
    def _oriented_points(
        face_use: FaceUse,
        arrangement,
    ) -> tuple[np.ndarray, ...]:
        _, edge_by_id, vertex_by_id = _arrangement_lookup(arrangement)
        points = []
        for edge_id in BlockTracer._oriented_edge_ids(
            face_use,
            arrangement,
        ):
            edge = edge_by_id.get(edge_id)
            if edge is None:
                return ()
            points.append(vertex_by_id[edge.start_vertex_id])
        return tuple(points)

    @staticmethod
    def _oriented_normal(
        face_use: FaceUse,
        arrangement,
    ) -> np.ndarray | None:
        points = BlockTracer._oriented_points(face_use, arrangement)
        if len(points) < 3:
            return None
        reference = points[0]
        normal = np.zeros(3, dtype=float)
        for index, point in enumerate(points):
            normal += np.cross(
                point - reference,
                points[(index + 1) % len(points)] - reference,
            )
        normal_norm = float(np.linalg.norm(normal))
        if normal_norm == 0.0:
            return None
        return normal / normal_norm

    @staticmethod
    def _edge_key(
        edge_id: EdgeId,
        arrangement,
        grid_size_m: float,
        *,
        use_quantized: bool,
    ) -> tuple:
        _, edge_by_id, vertex_by_id = _arrangement_lookup(arrangement)
        edge = edge_by_id.get(edge_id)
        if edge is None:
            return ()
        start = vertex_by_id.get(edge.start_vertex_id)
        end = vertex_by_id.get(edge.end_vertex_id)
        if start is None or end is None:
            return ()
        start_key = _coordinate_key(
            start,
            grid_size_m,
            use_quantized=use_quantized,
        )
        end_key = _coordinate_key(
            end,
            grid_size_m,
            use_quantized=use_quantized,
        )
        if start_key == end_key:
            return ()
        direction_bit = 0 if start_key < end_key else 1
        low, high = sorted((start_key, end_key))
        if not use_quantized:
            return low, high, direction_bit
        return low[0], high[0], low[1], high[1], direction_bit

    @staticmethod
    def _face_use_key(
        face_use: FaceUse,
        arrangement,
        grid_size_m: float,
        *,
        use_quantized: bool,
    ) -> tuple:
        points = BlockTracer._oriented_points(face_use, arrangement)
        if len(points) < 3:
            return ()
        point_keys = [
            _coordinate_key(
                point,
                grid_size_m,
                use_quantized=use_quantized,
            )
            for point in points
        ]
        if len(set(point_keys)) != len(point_keys):
            return ()
        minimum = min(point_keys)
        index = point_keys.index(minimum)
        forward = points[index:] + points[:index]
        reverse = (points[index],) + tuple(reversed(points[:index])) + tuple(
            reversed(points[index + 1 :])
        )
        forward_key = _sequence_key(
            forward,
            grid_size_m,
            use_quantized=use_quantized,
        )
        reverse_key = _sequence_key(
            reverse,
            grid_size_m,
            use_quantized=use_quantized,
        )
        if forward_key < reverse_key:
            loop_key = forward_key
            direction_bit = 0
        elif reverse_key < forward_key:
            loop_key = reverse_key
            direction_bit = 1
        else:
            return ()

        normal = BlockTracer._oriented_normal(face_use, arrangement)
        if normal is None:
            return ()
        normal_key = _coordinate_key(
            normal,
            grid_size_m,
            use_quantized=use_quantized,
        )
        if use_quantized:
            return loop_key, direction_bit, normal_key[0], normal_key[1]
        return loop_key, direction_bit, normal_key

    @staticmethod
    def _same_plane(
        first_normal: np.ndarray,
        second_normal: np.ndarray,
        angle_tolerance: float,
    ) -> bool:
        dot = min(
            1.0,
            abs(float(np.dot(first_normal, second_normal))),
        )
        cross = float(np.linalg.norm(np.cross(first_normal, second_normal)))
        angle = math.atan2(cross, dot)
        return angle <= angle_tolerance

    @staticmethod
    def _same_support_plane(
        first_use: FaceUse,
        first_normal: np.ndarray,
        second_use: FaceUse,
        second_normal: np.ndarray,
        faces_by_id: dict[FaceId, FacePatch],
    ) -> bool:
        first_face = faces_by_id.get(first_use.face_id)
        second_face = faces_by_id.get(second_use.face_id)
        if (
            first_face is not None
            and second_face is not None
            and first_face.support_surface_ids
            and second_face.support_surface_ids
        ):
            return bool(
                set(first_face.support_surface_ids)
                & set(second_face.support_surface_ids)
            )
        return float(np.linalg.norm(np.cross(first_normal, second_normal))) <= 1e-15

    @staticmethod
    def _candidate_angle(
        source: FaceUse,
        candidate: FaceUse,
        desired_edge_id: EdgeId,
        arrangement,
    ) -> float | None:
        source_normal = BlockTracer._oriented_normal(source, arrangement)
        candidate_normal = BlockTracer._oriented_normal(candidate, arrangement)
        if source_normal is None or candidate_normal is None:
            return None
        _, edge_by_id, vertex_by_id = _arrangement_lookup(arrangement)
        edge = edge_by_id.get(desired_edge_id)
        if edge is None:
            return None
        candidate_direction = (
            vertex_by_id[edge.end_vertex_id]
            - vertex_by_id[edge.start_vertex_id]
        )
        source_direction = -candidate_direction
        source_direction_norm = float(np.linalg.norm(source_direction))
        if source_direction_norm == 0.0:
            return None
        edge_direction = source_direction / source_direction_norm
        source_inward_tangent = np.cross(source_normal, edge_direction)
        candidate_inward_tangent = np.cross(
            candidate_normal,
            -edge_direction,
        )
        angle = math.atan2(
            float(
                np.dot(
                    edge_direction,
                    np.cross(
                        candidate_inward_tangent,
                        source_inward_tangent,
                    ),
                )
            ),
            float(
                np.dot(
                    source_inward_tangent,
                    candidate_inward_tangent,
                )
            ),
        )
        if angle < 0.0:
            angle += 2.0 * math.pi
        return angle

    @classmethod
    def _candidate_result(
        cls,
        source: FaceUse,
        desired_edge_id: EdgeId,
        candidates: list[FaceUse],
        arrangement,
        angle_tolerance: float,
        allow_multi_surface_edges: bool = False,
    ) -> OperationResult[FaceUse]:
        if not candidates:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="BLOCK_TRACE_STALLED",
                        severity=Severity.ERROR,
                        stage="reconstruction.block_tracing",
                        message="No valid next face candidate",
                    ),
                ),
            )

        source_normal = cls._oriented_normal(source, arrangement)
        if source_normal is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="FACE_TRACE_FAILED",
                        severity=Severity.ERROR,
                        stage="reconstruction.block_tracing",
                        message="Source face has no valid oriented normal",
                    ),
                ),
            )

        faces_by_id, _, _ = _arrangement_lookup(arrangement)

        angles: list[tuple[float, FaceUse, np.ndarray]] = []
        for candidate in candidates:
            candidate_normal = cls._oriented_normal(candidate, arrangement)
            angle = cls._candidate_angle(
                source,
                candidate,
                desired_edge_id,
                arrangement,
            )
            if angle is None or candidate_normal is None:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="reconstruction.block_tracing",
                            message="Candidate face angle could not be determined",
                        ),
                    ),
                )
            zero_angle = (
                angle < angle_tolerance
                or 2.0 * math.pi - angle < angle_tolerance
            )
            if zero_angle:
                if cls._same_support_plane(
                    source,
                    source_normal,
                    candidate,
                    candidate_normal,
                    faces_by_id,
                ):
                    if allow_multi_surface_edges:
                        candidate_keys = [
                            cls._face_use_key(
                                face_use,
                                arrangement,
                                1e-10,
                                use_quantized=True,
                            )
                            for face_use in candidates
                        ]
                        unique_candidates = [
                            face_use
                            for face_use, candidate_key in zip(
                                candidates,
                                candidate_keys,
                            )
                            if candidate_key
                            and candidate_keys.count(candidate_key) == 1
                        ]
                        if unique_candidates:
                            unique_candidates.sort(
                                key=lambda face_use: cls._face_use_key(
                                    face_use,
                                    arrangement,
                                    1e-10,
                                    use_quantized=True,
                                )
                            )
                            return OperationResult.ok(unique_candidates[0])
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_COPLANAR_OVERLAP",
                                severity=Severity.WARNING,
                                stage="reconstruction.block_tracing",
                                message="Coplanar zero-angle candidate is unsupported in P0",
                            ),
                        ),
                    )
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="reconstruction.block_tracing",
                            message="Candidate wedge angle is numerically uncertain",
                        ),
                    ),
                )
            angles.append((angle, candidate, candidate_normal))

        angles.sort(key=lambda item: item[0])
        tied = [
            item
            for item in angles
            if item[0] - angles[0][0] < angle_tolerance
        ]
        if len(tied) > 1:
            plane_reps: list[tuple[FaceUse, np.ndarray]] = []
            for _angle, cand_use, normal in tied:
                if not any(
                    cls._same_support_plane(
                        cand_use,
                        normal,
                        rep_use,
                        rep_normal,
                        faces_by_id,
                    )
                    for rep_use, rep_normal in plane_reps
                ):
                    plane_reps.append((cand_use, normal))
            same_structural_plane = len(plane_reps) < len(tied)
            if allow_multi_surface_edges:
                candidate_keys = [
                    cls._face_use_key(
                        cand_use,
                        arrangement,
                        1e-10,
                        use_quantized=True,
                    )
                    for _angle, cand_use, _normal in tied
                ]
                if len(set(candidate_keys)) == len(candidate_keys):
                    return OperationResult.ok(tied[0][1])
            if same_structural_plane or angles[0][0] - angles[1][0] == 0.0:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                            severity=Severity.WARNING,
                            stage="reconstruction.block_tracing",
                            message="Structurally tied next-face candidates are unsupported in P0",
                        ),
                    ),
                )
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    Diagnostic(
                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                        severity=Severity.WARNING,
                        stage="reconstruction.block_tracing",
                        message="Next-face rotation-angle tie is numerically uncertain",
                    ),
                ),
            )

        candidate = angles[0][1]
        noncoplanar_planes: list[tuple[FaceUse, np.ndarray]] = []
        for _angle, other_use, normal in angles:
            if cls._same_support_plane(
                source,
                source_normal,
                other_use,
                normal,
                faces_by_id,
            ):
                continue
            if not any(
                cls._same_support_plane(
                    other_use,
                    normal,
                    rep_use,
                    rep_normal,
                    faces_by_id,
                )
                for rep_use, rep_normal in noncoplanar_planes
            ):
                noncoplanar_planes.append((other_use, normal))
        if not allow_multi_surface_edges and len(noncoplanar_planes) > 1:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                        severity=Severity.WARNING,
                        stage="reconstruction.block_tracing",
                        message="P0 base edge is shared by multiple noncoplanar candidate planes",
                    ),
                ),
            )
        return OperationResult.ok(candidate)

    @staticmethod
    def _split_pinched_shell_uses(
        cleaned_uses: list[FaceUse],
        arrangement,
        angle_tolerance: float,
    ) -> list[list[FaceUse]]:
        """Split cleaned face uses into minimal closed-shell components.

        Ordinary edges (one ``+`` and one ``-`` use) join their two uses into
        the same component. Pinch edges carrying two or more ``+``/``-`` pairs
        are matched 1:1 by the smallest positive rotation angle so that each
        pair stays within its own closed component.
        """
        face_by_id, edge_by_id, _ = _arrangement_lookup(arrangement)
        uses_by_base_edge: dict[EdgeId, list[tuple[FaceUse, int]]] = {}
        for fu in cleaned_uses:
            face = face_by_id.get(fu.face_id)
            if face is None:
                continue
            for edge_id in face.outer_loop.edge_ids:
                edge = edge_by_id.get(edge_id)
                if edge is None:
                    continue
                base_id = min(int(edge_id), int(edge.reverse_edge_id))
                sign = fu.orientation
                if int(edge_id) != base_id:
                    sign = -sign
                uses_by_base_edge.setdefault(
                    EdgeId(base_id), []
                ).append((fu, sign))

        parent: dict[FaceUse, FaceUse] = {fu: fu for fu in cleaned_uses}

        def find(fu: FaceUse) -> FaceUse:
            root = fu
            while parent[root] is not root:
                root = parent[root]
            while parent[fu] is not root:
                parent[fu], fu = root, parent[fu]
            return root

        def union(first: FaceUse, second: FaceUse) -> None:
            root_first = find(first)
            root_second = find(second)
            if root_first is not root_second:
                parent[root_second] = root_first

        pinch_edges: list[tuple[EdgeId, list[FaceUse], list[FaceUse]]] = []
        for base_id, entries in uses_by_base_edge.items():
            positives = [fu for fu, sign in entries if sign > 0]
            negatives = [fu for fu, sign in entries if sign < 0]
            if len(positives) <= 1 and len(negatives) <= 1:
                for fu in positives:
                    for neg in negatives:
                        union(fu, neg)
            else:
                pinch_edges.append((base_id, positives, negatives))

        for base_id, positives, negatives in pinch_edges:
            # Pinch edge: match each positive use with the negative use giving
            # the smallest positive rotation angle (> 0), greedily by angle.
            desired_edge_id = edge_by_id[EdgeId(base_id)].reverse_edge_id
            pairs: list[tuple[float, FaceUse, FaceUse]] = []
            for pos in positives:
                for neg in negatives:
                    if pos.face_id == neg.face_id:
                        continue
                    angle = BlockTracer._candidate_angle(
                        pos,
                        neg,
                        desired_edge_id,
                        arrangement,
                    )
                    if (
                        angle is None
                        or angle <= angle_tolerance
                        or (2.0 * math.pi - angle) <= angle_tolerance
                    ):
                        continue
                    pairs.append((angle, pos, neg))
            pairs.sort(key=lambda item: (0 if find(item[1]) is find(item[2]) else 1, item[0]))
            matched_pos: set[FaceUse] = set()
            matched_neg: set[FaceUse] = set()
            for angle, pos, neg in pairs:
                if pos in matched_pos or neg in matched_neg:
                    continue
                matched_pos.add(pos)
                matched_neg.add(neg)
                union(pos, neg)
            # Fallback: keep unmatched uses connected so no face use is lost.
            for fu in positives:
                if fu not in matched_pos and negatives:
                    union(fu, negatives[0])
            for neg in negatives:
                if neg not in matched_neg and positives:
                    union(positives[0], neg)

        components: dict[FaceUse, list[FaceUse]] = {}
        for fu in cleaned_uses:
            components.setdefault(find(fu), []).append(fu)
        return list(components.values())

    def trace_shells(
        self,
        cleanup: FaceCleanupResult,
        working: WorkingModel,
        context: RunContext | None,
    ) -> OperationResult[tuple[Shell, ...]]:
        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="reconstruction.block_tracing",
                        message="Block tracing cancelled",
                    ),
                ),
            )
        if cleanup.arrangement.model_revision != working.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="reconstruction.block_tracing",
                        message="Face arrangement revision differs from working model",
                    ),
                ),
            )

        active_faces = [
            face
            for face in cleanup.arrangement.faces
            if face.face_id in cleanup.active_face_ids
        ]

        # Exclude exterior joint-pocket faces whose outer-loop centroid lies
        # outside the original solid. Faces on ORIGINAL_EXTERIOR boundary
        # surfaces are always kept, and the filter is skipped entirely when
        # the working model provides no usable exterior surfaces so that
        # active_faces can never become empty here.
        exterior_surfaces = [
            surface
            for surface in working.surfaces
            if BoundaryRole.ORIGINAL_EXTERIOR in surface.boundary_roles
        ]
        exterior_surface_ids = {
            surface.surface_id for surface in exterior_surfaces
        }
        if exterior_surfaces:
            _, pocket_edge_by_id, pocket_vertex_by_id = _arrangement_lookup(
                cleanup.arrangement
            )
            pocket_tolerance_m = 1e-5
            ext_face_pts = [
                pocket_vertex_by_id[pocket_edge_by_id[eid].start_vertex_id]
                for f in active_faces
                if exterior_surface_ids.intersection(f.support_surface_ids)
                for eid in f.outer_loop.edge_ids
                if eid in pocket_edge_by_id
                and pocket_edge_by_id[eid].start_vertex_id in pocket_vertex_by_id
            ]
            if ext_face_pts:
                ext_arr = np.asarray(ext_face_pts, dtype=np.float64)
                ext_min = np.min(ext_arr, axis=0) - pocket_tolerance_m
                ext_max = np.max(ext_arr, axis=0) + pocket_tolerance_m
                kept_faces = []
                for face in active_faces:
                    if exterior_surface_ids.intersection(
                        face.support_surface_ids
                    ):
                        kept_faces.append(face)
                        continue
                    points = [
                        pocket_vertex_by_id[pocket_edge_by_id[edge_id].start_vertex_id]
                        for edge_id in face.outer_loop.edge_ids
                        if edge_id in pocket_edge_by_id
                        and pocket_edge_by_id[edge_id].start_vertex_id
                        in pocket_vertex_by_id
                    ]
                    if not points:
                        kept_faces.append(face)
                        continue
                    centroid = np.mean(np.asarray(points), axis=0)
                    if np.all(centroid >= ext_min) and np.all(centroid <= ext_max):
                        kept_faces.append(face)
                if kept_faces:
                    active_faces = kept_faces

        if not active_faces:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="FACE_TRACE_FAILED",
                        severity=Severity.ERROR,
                        stage="reconstruction.block_tracing",
                        message="No active faces are available for shell tracing",
                    ),
                ),
            )

        caps = (
            context.config.requested_capabilities
            if context is not None
            else None
        )
        allow_multi_pair = bool(
            caps is not None
            and (
                getattr(caps, "multi_surface_edges", False)
                or getattr(caps, "concave_polygons", False)
                or getattr(caps, "multiple_shells", False)
            )
        )
        solid_center = None
        if allow_multi_pair and exterior_surfaces:
            ext_pts = [
                pocket_vertex_by_id[pocket_edge_by_id[eid].start_vertex_id]
                for f in active_faces
                if exterior_surface_ids.intersection(f.support_surface_ids)
                for eid in f.outer_loop.edge_ids
                if eid in pocket_edge_by_id
                and pocket_edge_by_id[eid].start_vertex_id in pocket_vertex_by_id
            ]
            if ext_pts:
                solid_center = np.mean(np.asarray(ext_pts), axis=0)
        remaining: dict[tuple, FaceUse] = {}
        face_use_index = 0
        for face in active_faces:
            is_ext_face = bool(
                exterior_surface_ids.intersection(face.support_surface_ids)
            )
            p0 = None
            if solid_center is not None and is_ext_face and face.outer_loop.edge_ids:
                eid0 = face.outer_loop.edge_ids[0]
                if eid0 in pocket_edge_by_id:
                    vid0 = pocket_edge_by_id[eid0].start_vertex_id
                    p0 = pocket_vertex_by_id.get(vid0)
            for orientation in (-1, 1):
                if p0 is not None and solid_center is not None:
                    n_vec = self._oriented_normal(
                        FaceUse(
                            face_use_id=FaceUseId(0),
                            face_id=face.face_id,
                            orientation=orientation,
                        ),
                        cleanup.arrangement,
                    )
                    if n_vec is not None and float(np.dot(p0 - solid_center, n_vec)) < 0.0:
                        continue
                face_use = FaceUse(
                    face_use_id=FaceUseId(face_use_index),
                    face_id=face.face_id,
                    orientation=orientation,
                )
                face_use_index += 1
                remaining[(face.face_id, orientation)] = face_use

        candidates_by_edge: dict[EdgeId, list[FaceUse]] = {}
        for face_use in remaining.values():
            for edge_id in self._oriented_edge_ids(
                face_use,
                cleanup.arrangement,
            ):
                candidates_by_edge.setdefault(edge_id, []).append(face_use)

        edge_by_id = {
            edge.edge_id: edge
            for edge in cleanup.arrangement.network.edges
        }
        grid_size_m = (
            context.config.tolerances.position_residual_m
            if context is not None
            else 1e-10
        )
        angle_tolerance = (
            context.config.tolerances.angle_rad
            if context is not None
            else 1e-10
        )
        use_quantized_keys = _uses_quantized_keys(
            cleanup.arrangement,
            grid_size_m,
        )
        shells: list[Shell] = []
        output_face_use_index = 0
        maximum_steps = (
            context.config.maximum_trace_steps
            if context is not None
            else 100000
        )

        def _require_edge_key(edge_id: EdgeId) -> tuple | None:
            key = self._edge_key(
                edge_id,
                cleanup.arrangement,
                grid_size_m,
                use_quantized=use_quantized_keys,
            )
            return key if key else None

        while remaining:
            if context is not None and context.cancellation.is_cancelled:
                return OperationResult.stop(
                    OperationStatus.CANCELLED,
                    diagnostics=(
                        Diagnostic(
                            code="CANCELLED",
                            severity=Severity.WARNING,
                            stage="reconstruction.block_tracing",
                            message="Block tracing cancelled",
                        ),
                    ),
                )

            keyed_face_uses: list[tuple[tuple, FaceUse]] = []
            for face_use in remaining.values():
                key = self._face_use_key(
                    face_use,
                    cleanup.arrangement,
                    grid_size_m,
                    use_quantized=use_quantized_keys,
                )
                if not key:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="reconstruction.block_tracing",
                                message="Face use has degenerate key or repeated vertex",
                            ),
                        ),
                    )
                keyed_face_uses.append((key, face_use))

            minimum_key = min(key for key, _face_use in keyed_face_uses)
            minimum_face_uses = [
                face_use
                for key, face_use in keyed_face_uses
                if key == minimum_key
            ]
            if len(minimum_face_uses) != 1:
                faces_by_id = {
                    face.face_id: face
                    for face in cleanup.arrangement.faces
                }
                source_sets = {
                    tuple(
                        sorted(
                            str(source_id)
                            for source_id in faces_by_id[face_use.face_id].source.source_ids
                        )
                    )
                    for face_use in minimum_face_uses
                    if face_use.face_id in faces_by_id
                }
                different_sources = len(source_sets) > 1
                return OperationResult.stop(
                    (
                        OperationStatus.UNSUPPORTED
                        if different_sources
                        else OperationStatus.FAILED
                    ),
                    diagnostics=(
                        Diagnostic(
                            code=(
                                "UNSUPPORTED_MULTI_SURFACE_EVENT"
                                if different_sources
                                else "INVALID_EDGE_INCIDENCE"
                            ),
                            severity=(
                                Severity.WARNING
                                if different_sources
                                else Severity.ERROR
                            ),
                            stage="reconstruction.block_tracing",
                            message=(
                                "Complete FaceUse geometric tie has multiple "
                                "sources"
                                if different_sources
                                else "Complete FaceUse geometric tie indicates "
                                "an internal duplicate"
                            ),
                        ),
                    ),
                )
            current = minimum_face_uses[0]
            caps = (
                context.config.requested_capabilities
                if context is not None
                else None
            )
            allow_multi_pair = bool(
                caps is not None
                and (
                    getattr(caps, "multi_surface_edges", False)
                    or getattr(caps, "concave_polygons", False)
                    or getattr(caps, "multiple_shells", False)
                )
            )
            bucket = EdgeCancellationBucket(
                cleanup.arrangement.network,
                allow_multi_pair=allow_multi_pair,
            )
            shell_face_uses: list[FaceUse] = []
            used: set[tuple] = set()
            used_face_ids: set[FaceId] = set()
            entry_edge_by_use: dict[tuple, EdgeId] = {}
            step = 0

            while True:
                if context is not None and context.cancellation.is_cancelled:
                    return OperationResult.stop(
                        OperationStatus.CANCELLED,
                        diagnostics=(
                            Diagnostic(
                                code="CANCELLED",
                                severity=Severity.WARNING,
                                stage="reconstruction.block_tracing",
                                message="Block tracing cancelled",
                            ),
                        ),
                    )
                step += 1
                if step > maximum_steps:
                    return OperationResult.stop(
                        OperationStatus.RESOURCE_LIMIT,
                        diagnostics=(
                            Diagnostic(
                                code="BLOCK_TRACE_STALLED",
                                severity=Severity.ERROR,
                                stage="reconstruction.block_tracing",
                                message="Shell tracing exceeded maximum_trace_steps",
                            ),
                        ),
                    )

                current_key = (current.face_id, current.orientation)
                used.add(current_key)
                used_face_ids.add(current.face_id)
                shell_face_uses.append(current)
                result = bucket.add_face_use(current, cleanup.arrangement)
                if not result.is_success:
                    return result
                if bucket.is_empty():
                    break

                unmatched = bucket.unmatched_uses()
                edge_options: dict[
                    EdgeId,
                    tuple[
                        EdgeId,
                        FaceUse,
                        list[FaceUse],
                        OperationResult[FaceUse],
                    ],
                ] = {}
                for base_edge_id, balance in unmatched.items():
                    if not allow_multi_pair and abs(balance) != 1:
                        return OperationResult.stop(
                            OperationStatus.UNSUPPORTED,
                            diagnostics=(
                                Diagnostic(
                                    code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                    severity=Severity.WARNING,
                                    stage="reconstruction.block_tracing",
                                    message="P0 edge use multiplicity is not one",
                                ),
                            ),
                        )
                    if allow_multi_pair and abs(balance) < 1:
                        continue
                    current_edge = edge_by_id[base_edge_id]
                    desired_edge_id = (
                        current_edge.reverse_edge_id
                        if balance > 0
                        else base_edge_id
                    )
                    source_face_use = (
                        bucket.unmatched_source(base_edge_id) or current
                    )
                    candidates = [
                        candidate
                        for candidate in candidates_by_edge.get(
                            desired_edge_id,
                            (),
                        )
                        if (candidate.face_id, candidate.orientation)
                        in remaining
                        and (candidate.face_id, candidate.orientation)
                        not in used
                        and (
                            allow_multi_pair
                            or candidate.face_id
                            not in used_face_ids
                        )
                        and (candidate.face_id, candidate.orientation)
                        != (
                            current.face_id,
                            -current.orientation,
                        )
                        and (candidate.face_id, candidate.orientation)
                        != (
                            source_face_use.face_id,
                            -source_face_use.orientation,
                        )
                    ]
                    if allow_multi_pair and not candidates:
                        reverse_face_uses = {
                            (
                                current.face_id,
                                -current.orientation,
                            ),
                            (
                                source_face_use.face_id,
                                -source_face_use.orientation,
                            ),
                        }
                        candidates = [
                            candidate
                            for candidate in candidates_by_edge.get(
                                desired_edge_id,
                                (),
                            )
                            if (candidate.face_id, candidate.orientation)
                            in remaining
                            and (candidate.face_id, candidate.orientation)
                            not in used
                            and (candidate.face_id, candidate.orientation)
                            in reverse_face_uses
                        ]
                    if not candidates:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="BLOCK_TRACE_STALLED",
                                    severity=Severity.ERROR,
                                    stage="reconstruction.block_tracing",
                                    message="No next face can cancel an unmatched edge",
                                ),
                            ),
                        )
                    edge_options[base_edge_id] = (
                        desired_edge_id,
                        source_face_use,
                        candidates,
                        self._candidate_result(
                            source_face_use,
                            desired_edge_id,
                            candidates,
                            cleanup.arrangement,
                            angle_tolerance,
                            bool(
                                getattr(
                                    context.config.requested_capabilities,
                                    "multi_surface_edges",
                                    False,
                                )
                            ) if context is not None else False,
                        ),
                    )

                ordered_base_edges: list[EdgeId] = []
                frontier = [current] + [
                    face_use
                    for face_use in shell_face_uses
                    if face_use != current
                ]
                unmatched_base_edges = set(unmatched)
                for face_use in frontier:
                    oriented_edges = self._oriented_edge_ids(
                        face_use,
                        cleanup.arrangement,
                    )
                    if not any(
                        bucket._base_edge_id(edge_id) in unmatched_base_edges
                        for edge_id in oriented_edges
                    ):
                        continue
                    entry_edge = entry_edge_by_use.get(
                        (face_use.face_id, face_use.orientation)
                    )
                    if entry_edge is not None and entry_edge in oriented_edges:
                        entry_index = oriented_edges.index(entry_edge)
                        oriented_edges = (
                            oriented_edges[entry_index + 1 :]
                            + oriented_edges[: entry_index + 1]
                        )
                    else:
                        oriented_points = self._oriented_points(
                            face_use,
                            cleanup.arrangement,
                        )
                        if len(oriented_points) != len(oriented_edges) or not oriented_points:
                            return OperationResult.stop(
                                OperationStatus.FAILED,
                                diagnostics=(
                                    Diagnostic(
                                        code="INVALID_EDGE_INCIDENCE",
                                        severity=Severity.ERROR,
                                        stage="reconstruction.block_tracing",
                                        message="Face loop edges and points are inconsistent",
                                    ),
                                ),
                            )
                        point_keys = [
                            _coordinate_key(
                                point,
                                grid_size_m,
                                use_quantized=use_quantized_keys,
                            )
                            for point in oriented_points
                        ]
                        min_index = point_keys.index(min(point_keys))
                        oriented_edges = (
                            oriented_edges[min_index:]
                            + oriented_edges[:min_index]
                        )
                    for edge_id in oriented_edges:
                        base_edge_id = bucket._base_edge_id(edge_id)
                        if base_edge_id is None:
                            return OperationResult.stop(
                                OperationStatus.FAILED,
                                diagnostics=(
                                    Diagnostic(
                                        code="INVALID_EDGE_INCIDENCE",
                                        severity=Severity.ERROR,
                                        stage="reconstruction.block_tracing",
                                        message="Face references an unknown edge",
                                    ),
                                ),
                            )
                        if (
                            base_edge_id in edge_options
                            and base_edge_id not in ordered_base_edges
                        ):
                            ordered_base_edges.append(base_edge_id)

                remaining_unmatched: list[tuple[tuple, EdgeId]] = []
                for base_edge_id in edge_options:
                    if base_edge_id in ordered_base_edges:
                        continue
                    key = _require_edge_key(base_edge_id)
                    if key is None:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="INVALID_EDGE_INCIDENCE",
                                    severity=Severity.ERROR,
                                    stage="reconstruction.block_tracing",
                                    message="Unmatched edge has degenerate key",
                                ),
                            ),
                        )
                    remaining_unmatched.append((key, base_edge_id))
                remaining_unmatched.sort(key=lambda item: item[0])
                ordered_base_edges.extend(
                    base_edge_id for _key, base_edge_id in remaining_unmatched
                )

                for base_edge_id in ordered_base_edges:
                    selection = edge_options[base_edge_id][3]
                    if not selection.is_success or selection.value is None:
                        return selection

                single_candidate_edges = [
                    base_edge_id
                    for base_edge_id in ordered_base_edges
                    if len(edge_options[base_edge_id][2]) == 1
                ]
                selected_edge_id = (
                    single_candidate_edges[0]
                    if single_candidate_edges
                    else ordered_base_edges[0]
                )
                desired_edge_id, _source_face_use, _cands, selection = (
                    edge_options[selected_edge_id]
                )
                if not selection.is_success or selection.value is None:
                    return selection
                next_face_use = selection.value
                entry_edge_by_use[
                    (next_face_use.face_id, next_face_use.orientation)
                ] = desired_edge_id
                current = next_face_use

            for face_use in shell_face_uses:
                remaining.pop(
                    (face_use.face_id, face_use.orientation),
                    None,
                )
            if allow_multi_pair:
                # Split into minimal closed-shell components BEFORE stripping
                # internal slit pairs so that shared joint walls between
                # distinct pinched blocks are preserved.
                components = self._split_pinched_shell_uses(
                    shell_face_uses,
                    cleanup.arrangement,
                    angle_tolerance,
                )
                for raw_component in components:
                    orientations_by_face: dict[FaceId, set[int]] = {}
                    for fu in raw_component:
                        orientations_by_face.setdefault(
                            fu.face_id, set()
                        ).add(fu.orientation)
                    slit_face_ids = {
                        fid
                        for fid, oris in orientations_by_face.items()
                        if -1 in oris and 1 in oris
                    }
                    component_uses = [
                        fu
                        for fu in raw_component
                        if fu.face_id not in slit_face_ids
                    ]
                    if not component_uses:
                        continue
                    next_shell_index = len(shells)
                    shells.append(
                        Shell(
                            shell_id=ShellId(next_shell_index),
                            face_uses=tuple(
                                FaceUse(
                                    face_use_id=FaceUseId(idx),
                                    face_id=face_use.face_id,
                                    orientation=face_use.orientation,
                                )
                                for idx, face_use in enumerate(component_uses)
                            ),
                        )
                    )
                    output_face_use_index += len(component_uses)
            else:
                next_shell_index = len(shells)
                shells.append(
                    Shell(
                        shell_id=ShellId(next_shell_index),
                        face_uses=tuple(
                            FaceUse(
                                face_use_id=FaceUseId(
                                    output_face_use_index + index
                                ),
                                face_id=face_use.face_id,
                                orientation=face_use.orientation,
                            )
                            for index, face_use in enumerate(shell_face_uses)
                        ),
                    )
                )
                output_face_use_index += len(shell_face_uses)

        return OperationResult.ok(tuple(shells))
