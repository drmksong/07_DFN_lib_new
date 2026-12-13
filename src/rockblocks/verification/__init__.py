"""Verification package."""

from rockblocks.verification.reference_oracle import (
    OracleConvexCell,
    OraclePlane,
    ReferenceOracle,
    ReferenceOracleResult,
    compute_reference_oracle,
)

__all__ = [
    "OraclePlane",
    "OracleConvexCell",
    "ReferenceOracleResult",
    "ReferenceOracle",
    "compute_reference_oracle",
]
