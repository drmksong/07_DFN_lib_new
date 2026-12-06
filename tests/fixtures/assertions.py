"""Assertions shared by P0 system-verification cases."""

import numpy as np

from rockblocks.application.config import RunConfig
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from tests.fixtures.builders import system_config


def require_approved(
    result: ReconstructionRunResult,
) -> None:
    assert result.status == OperationStatus.SUCCESS, result.diagnostics
    assert result.validated_system is not None


def block_volumes(
    result: ReconstructionRunResult,
    config: RunConfig | None = None,
) -> tuple[float, ...]:
    require_approved(result)
    assert result.validated_system is not None
    system = result.validated_system.candidate_system
    backend = PythonGeometryBackend((config or system_config()).tolerances)
    shells = {
        shell.shell_id: shell
        for shell in system.shells
    }
    volumes = []
    for block in system.blocks:
        measured = backend.measure_shell(
            shells[block.outer_shell_id],
            system.arrangement,
        )
        assert measured.is_success and measured.value is not None
        volumes.append(measured.value.value)
    return tuple(sorted(volumes))


def assert_case(
    result: ReconstructionRunResult,
    *,
    expected_volumes: tuple[float, ...],
    expected_interfaces: int,
    config: RunConfig | None = None,
    volume_atol: float = 1e-9,
) -> None:
    require_approved(result)
    assert result.validated_system is not None
    system = result.validated_system.candidate_system
    assert len(system.blocks) == len(expected_volumes)
    internal_interfaces = tuple(
        interface
        for interface in result.validated_system.interfaces
        if BoundaryRole.JOINT_INTERFACE in interface.boundary_roles
    )
    assert len(internal_interfaces) == expected_interfaces
    np.testing.assert_allclose(
        block_volumes(result, config),
        sorted(expected_volumes),
        rtol=1e-8,
        atol=volume_atol,
    )
