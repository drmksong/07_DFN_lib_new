"""Repair policy."""

from dataclasses import dataclass
import math


@dataclass(frozen=True, slots=True)
class RepairPolicy:
    policy_id: str
    enabled: bool
    maximum_attempts: int
    maximum_displacement_m: float
    allowed_operation_codes: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.maximum_attempts < 0:
            raise ValueError("maximum_attempts must be non-negative")
        if (
            not math.isfinite(self.maximum_displacement_m)
            or self.maximum_displacement_m < 0.0
        ):
            raise ValueError("maximum_displacement_m must be finite and non-negative")
