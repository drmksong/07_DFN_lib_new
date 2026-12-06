"""Execution reporting."""

from rockblocks.application.context import RunContext
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.verification import VerificationReport


def write_run_manifest(
    result: ReconstructionRunResult,
    context: RunContext,
) -> str:
    payload = {
        "run_id": context.run_id,
        "backend_name": context.config.geometry_backend,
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
        "run_manifest_ref": "manifest.json",
        "settings": {
            "save_checkpoints": context.config.save_checkpoints,
            "maximum_trace_steps": context.config.maximum_trace_steps,
            "geometry_backend": context.config.geometry_backend,
        },
    }
    return context.artifact_store.write_json("manifest.json", payload)


def write_verification_summary(
    report: VerificationReport,
    context: RunContext,
) -> str:
    payload = {
        "run_id": context.run_id,
        "profile_id": report.profile_id,
        "model_revision": report.model_revision,
        "checks": [
            {
                "check_id": check.check_id,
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
        f"- Model revision: `{report.model_revision}`",
    ]
    summary_lines.extend(
        f"- `{check.check_id}`: {check.status.value} — {check.method}"
        for check in report.checks
    )
    context.artifact_store.write_text(
        "verification_summary.md",
        "\n".join(summary_lines) + "\n",
    )
    return report_ref
