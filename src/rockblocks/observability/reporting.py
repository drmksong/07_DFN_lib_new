"""Execution reporting."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from importlib.metadata import PackageNotFoundError, version as package_version
from typing import TYPE_CHECKING, Mapping, Sequence

from rockblocks.domain.enums import CheckStatus
from rockblocks.domain.verification import VerificationReport

if TYPE_CHECKING:
    from rockblocks.application.context import RunContext
    from rockblocks.application.results import ReconstructionRunResult


def _code_version() -> str:
    try:
        return package_version("rockblocks")
    except PackageNotFoundError:
        return "0.1.0"


def write_run_manifest(
    result: ReconstructionRunResult,
    context: RunContext,
    *,
    backend_version: str | None = None,
    backend_capabilities: object | None = None,
    executed_stages: Sequence[str] = (),
    repair_history_ref: str | None = None,
) -> str:
    capabilities_payload = (
        asdict(backend_capabilities)
        if backend_capabilities is not None and is_dataclass(backend_capabilities)
        else None
    )
    payload = {
        "run_id": context.run_id,
        "code_version": _code_version(),
        "backend_name": context.config.geometry_backend,
        "backend_version": backend_version or f"{context.config.geometry_backend}-p0",
        "requested_capabilities": asdict(context.config.requested_capabilities),
        "backend_capabilities": capabilities_payload,
        "model_revision": (
            result.validated_system.candidate_system.model_revision
            if result.validated_system is not None
            else (
                result.candidate_system.model_revision
                if result.candidate_system is not None
                else (
                    result.working_model.model_revision
                    if result.working_model is not None
                    else None
                )
            )
        ),
        "executed_stages": list(executed_stages),
        "final_status": result.status,
        "candidate_present": result.candidate_system is not None,
        "validated_present": result.validated_system is not None,
        "diagnostics": [
            {
                "code": diagnostic.code,
                "severity": diagnostic.severity.value,
                "stage": diagnostic.stage,
                "message": diagnostic.message,
            }
            for diagnostic in result.diagnostics
        ],
        "verification_report_ref": result.verification_report_ref,
        "repair_history_ref": repair_history_ref,
        "run_manifest_ref": "manifest.json",
        "settings": {
            "geometry_backend": context.config.geometry_backend,
            "save_checkpoints": context.config.save_checkpoints,
            "maximum_trace_steps": context.config.maximum_trace_steps,
            "tolerances": asdict(context.config.tolerances),
            "normalization_policy": asdict(context.config.normalization_policy),
            "repair_policy": asdict(context.config.repair_policy),
            "verification_profile": asdict(context.config.verification_profile),
        },
    }
    return context.artifact_store.write_json("manifest.json", payload)


def write_verification_summary(
    report: VerificationReport,
    context: RunContext,
) -> str:
    overall_passed = bool(report.checks) and all(
        check.status == CheckStatus.PASS for check in report.checks
    )
    payload = {
        "run_id": context.run_id,
        "profile_id": report.profile_id,
        "model_revision": report.model_revision,
        "passed": overall_passed,
        "checks": [
            {
                "check_id": check.check_id,
                "executed": check.status != CheckStatus.NOT_RUN,
                "status": check.status.value,
                "method": check.method,
                "diagnostics": [
                    {
                        "code": diagnostic.code,
                        "severity": diagnostic.severity.value,
                        "stage": diagnostic.stage,
                        "message": diagnostic.message,
                    }
                    for diagnostic in check.diagnostics
                ],
                "evidence_refs": check.evidence_refs,
            }
            for check in report.checks
        ],
    }
    report_ref = context.artifact_store.write_json(
        "verification_report.json",
        payload,
    )
    summary_lines = [
        f"# Verification Summary: {report.profile_id}",
        "",
        f"- Run ID: `{context.run_id}`",
        f"- Model revision: `{report.model_revision}`",
        f"- Overall status: `{'PASS' if overall_passed else 'NOT_APPROVED'}`",
        "",
    ]
    for check in report.checks:
        executed_label = "executed" if check.status != CheckStatus.NOT_RUN else "not_run"
        summary_lines.append(
            f"- `{check.check_id}` ({executed_label}): {check.status.value} — {check.method}"
        )
        for diagnostic in check.diagnostics:
            summary_lines.append(
                f"  - diagnostic [{diagnostic.severity.value}] `{diagnostic.code}` ({diagnostic.stage}): {diagnostic.message}"
            )
        if check.evidence_refs:
            summary_lines.append(
                "  - evidence_refs: "
                + ", ".join(f"`{ref}`" for ref in check.evidence_refs)
            )
    context.artifact_store.write_text(
        "verification_summary.md",
        "\n".join(summary_lines) + "\n",
    )
    return report_ref


def write_embedding_summary(
    payload: Mapping[str, object],
    context: RunContext,
) -> str:
    return context.artifact_store.write_json(
        "embedding_summary.json",
        payload,
    )
