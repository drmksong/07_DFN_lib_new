"""Normalization policy."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NormalizationPolicy:
    policy_id: str
    allow_coordinate_changes: bool
    allow_vertex_snapping: bool
    allow_coplanar_consolidation: bool
    require_source_compatibility: bool
    allow_origin_shift: bool = False
