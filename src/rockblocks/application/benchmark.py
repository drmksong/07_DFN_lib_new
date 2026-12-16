"""R2 profiling and MLX benchmark tooling."""

from __future__ import annotations

import argparse
import cProfile
import json
import os
from pathlib import Path
import pstats
from time import perf_counter

from rockblocks.application.paper_pipeline import (
    create_paper_run_config,
    run_paper_experiment,
)
from rockblocks.geometry.backend.mlx_ops import mlx_availability
from rockblocks.verification.service import VerificationService


WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INPUT = "examples/example_hdcloudjnt_tundemo_204.json"
DEFAULT_OUTPUT = "out/benchmark_r2"


def _resolve_workspace_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = WORKSPACE_ROOT / path
    return path.resolve()


def _validate_output_directory(output: str | Path) -> Path:
    resolved = _resolve_workspace_path(output)
    if resolved == Path("/"):
        raise ValueError("Benchmark output must not be the system root")
    for forbidden in (
        Path("/tmp"),
        Path("/tmp").resolve(),
        Path("/var/tmp"),
        Path("/var/tmp").resolve(),
    ):
        if resolved == forbidden or resolved.is_relative_to(forbidden):
            raise ValueError("Benchmark output must not use /tmp or /var/tmp")
    return resolved


def _set_mlx_mode(enabled: bool) -> None:
    os.environ["ROCKBLOCKS_DISABLE_MLX"] = "0" if enabled else "1"
    mlx_availability.cache_clear()


def _hotspots(
    profile: cProfile.Profile,
    top_n: int,
) -> dict[str, list[dict[str, object]]]:
    stats = pstats.Stats(profile)
    records: list[tuple[tuple[str, int, str], tuple[object, ...]]] = [
        (key, value)
        for key, value in stats.stats.items()
    ]
    records.sort(key=lambda item: float(item[1][3]), reverse=True)

    def render(
        entries: list[tuple[tuple[str, int, str], tuple[object, ...]]],
    ) -> list[dict[str, object]]:
        return [
            {
                "function": f"{filename}:{line}:{function}",
                "filename": filename,
                "line": int(line),
                "ncalls": int(value[1]),
                "primitive_calls": int(value[0]),
                "cumtime_s": round(float(value[3]), 9),
                "tottime_s": round(float(value[2]), 9),
            }
            for (filename, line, function), value in entries[:top_n]
        ]

    all_hotspots = render(records)
    rockblocks_hotspots = render([
        entry
        for entry in records
        if "/rockblocks/" in entry[0][0].replace("\\", "/")
        or "/src/rockblocks/" in entry[0][0].replace("\\", "/")
    ])
    return {
        "all": all_hotspots,
        "rockblocks": rockblocks_hotspots,
    }


def _run_benchmark(
    input_path: Path,
    output_directory: Path,
    *,
    infinite_joints: bool,
    occt_excavation: bool,
    fast_verify: bool,
    mlx_enabled: bool,
    top_n: int,
) -> dict[str, object]:
    _set_mlx_mode(mlx_enabled)

    mode_name = "mlx_on" if mlx_enabled else "mlx_off"
    mode_output = output_directory / mode_name
    mode_output.mkdir(parents=True, exist_ok=True)
    config = create_paper_run_config(fast_verify=fast_verify)

    collected_check_timings: dict[str, float] = {}
    original_verify = VerificationService.verify

    def timed_verify(self, *args, **kwargs):
        self.check_timings = {}
        report = original_verify(self, *args, **kwargs)
        for check_id, elapsed in self.check_timings.items():
            collected_check_timings[check_id] = (
                collected_check_timings.get(check_id, 0.0) + float(elapsed)
            )
        return report

    VerificationService.verify = timed_verify
    profile = cProfile.Profile()
    profile.enable()
    started = perf_counter()
    try:
        result = run_paper_experiment(
            input_path,
            config,
            output_directory=mode_output,
            export_result_bundle=False,
            occt_excavation=occt_excavation,
            infinite_joints=infinite_joints,
            fast_verify=fast_verify,
        )
    finally:
        elapsed = perf_counter() - started
        profile.disable()
        VerificationService.verify = original_verify
        mlx_availability.cache_clear()

    pipeline_value = result.value
    stage_durations = (
        dict(pipeline_value.stage_durations_s)
        if pipeline_value is not None
        else {}
    )
    return {
        "mlx_enabled": mlx_enabled,
        "mlx_available": mlx_availability(),
        "status": result.status.value,
        "failed_stage": (
            pipeline_value.failed_stage
            if pipeline_value is not None
            else None
        ),
        "diagnostics": [
            {
                "code": diagnostic.code,
                "stage": diagnostic.stage,
                "message": diagnostic.message,
            }
            for diagnostic in result.diagnostics
        ],
        "total_seconds": round(elapsed, 9),
        "stage_durations_s": {
            key: round(float(value), 9)
            for key, value in stage_durations.items()
        },
        "check_timings_s": {
            key: round(float(value), 9)
            for key, value in sorted(collected_check_timings.items())
        },
        "hotspots": _hotspots(profile, top_n),
    }


def _markdown_table(headers: list[str], rows: list[list[object]]) -> str:
    header_row = "| " + " | ".join(headers) + " |"
    separator = "| " + " | ".join("---" for _ in headers) + " |"
    body = "\n".join(
        "| " + " | ".join(str(value) for value in row) + " |"
        for row in rows
    )
    return "\n".join((header_row, separator, body))


def _build_markdown(summary: dict[str, object]) -> str:
    runs = summary["runs"]
    lines = [
        "# RockBlocks R2 Phase Benchmark",
        "",
        "## Configuration",
        "",
        f"- Input: `{summary['input']}`",
        f"- Infinite joints: `{summary['configuration']['infinite_joints']}`",
        f"- OCCT excavation: `{summary['configuration']['occt_excavation']}`",
        f"- Fast verify: `{summary['configuration']['fast_verify']}`",
        "",
        "## Run Summary",
        "",
    ]
    run_rows: list[list[object]] = []
    for run in runs:
        run_rows.append([
            "ON" if run["mlx_enabled"] else "OFF",
            run["status"],
            f"{run['total_seconds']:.9f}",
            run["mlx_available"],
        ])
    lines.append(_markdown_table(["MLX", "Status", "Total (s)", "MLX available"], run_rows))
    lines.append("")

    if summary["mlx_speed_ratio"]:
        ratio = summary["mlx_speed_ratio"]
        lines.extend([
            "## MLX Speed Ratio",
            "",
            f"- OFF/ON total time ratio: `{ratio['off_on_total_time_ratio']:.6f}`",
            f"- ON versus OFF speedup: `{ratio['mlx_on_speedup_vs_off']:.6f}x`",
            "",
        ])

    for run in runs:
        mode = "MLX ON" if run["mlx_enabled"] else "MLX OFF"
        lines.extend([
            f"## {mode} Stage Times",
            "",
        ])
        stage_rows = [
            [stage, f"{elapsed:.9f}"]
            for stage, elapsed in run["stage_durations_s"].items()
        ]
        lines.append(_markdown_table(
            ["Stage", "Seconds"],
            stage_rows or [["(none)", "0.000000000"]],
        ))
        lines.extend(["", f"## {mode} Verification Check Times", ""])
        check_rows = [
            [check_id, f"{elapsed:.9f}"]
            for check_id, elapsed in run["check_timings_s"].items()
        ]
        lines.append(_markdown_table(
            ["Check ID", "Seconds"],
            check_rows or [["(none)", "0.000000000"]],
        ))
        lines.extend(["", f"## {mode} Top All-Function Hotspots", ""])
        hotspot_rows = [
            [
                hotspot["cumtime_s"],
                hotspot["tottime_s"],
                hotspot["ncalls"],
                hotspot["primitive_calls"],
                hotspot["function"],
            ]
            for hotspot in run["hotspots"]["all"]
        ]
        lines.append(_markdown_table(
            ["Cumtime (s)", "Tottime (s)", "ncalls", "Primitive", "Function"],
            hotspot_rows or [["0", "0", "0", "0", "(none)"]],
        ))
        lines.extend(["", f"## {mode} Top RockBlocks Hotspots", ""])
        internal_rows = [
            [
                hotspot["cumtime_s"],
                hotspot["tottime_s"],
                hotspot["ncalls"],
                hotspot["primitive_calls"],
                hotspot["function"],
            ]
            for hotspot in run["hotspots"]["rockblocks"]
        ]
        lines.append(_markdown_table(
            ["Cumtime (s)", "Tottime (s)", "ncalls", "Primitive", "Function"],
            internal_rows or [["0", "0", "0", "0", "(none)"]],
        ))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m rockblocks.application.benchmark",
        description="Run the RockBlocks R2 Phase profiling benchmark.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        default=Path(DEFAULT_INPUT),
        help="Model JSON path",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(DEFAULT_OUTPUT),
        help="Benchmark output directory",
    )
    parser.add_argument("--infinite-joints", action="store_true")
    parser.add_argument("--occt", action="store_true")
    parser.add_argument("--fast-verify", action="store_true")
    parser.add_argument("--compare-mlx", action="store_true")
    parser.add_argument("--top-n", type=int, default=25)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.top_n <= 0:
        parser.error("--top-n must be positive")

    input_path = _resolve_workspace_path(args.input)
    if not input_path.is_file():
        parser.error(f"Input model does not exist: {input_path}")
    try:
        output_directory = _validate_output_directory(args.output)
    except ValueError as exc:
        parser.error(str(exc))
    output_directory.mkdir(parents=True, exist_ok=True)

    original_mlx_disable = os.environ.get("ROCKBLOCKS_DISABLE_MLX")
    try:
        if args.compare_mlx:
            runs = [
                _run_benchmark(
                    input_path,
                    output_directory,
                    infinite_joints=args.infinite_joints,
                    occt_excavation=args.occt,
                    fast_verify=args.fast_verify,
                    mlx_enabled=True,
                    top_n=args.top_n,
                ),
                _run_benchmark(
                    input_path,
                    output_directory,
                    infinite_joints=args.infinite_joints,
                    occt_excavation=args.occt,
                    fast_verify=args.fast_verify,
                    mlx_enabled=False,
                    top_n=args.top_n,
                ),
            ]
        else:
            runs = [
                _run_benchmark(
                    input_path,
                    output_directory,
                    infinite_joints=args.infinite_joints,
                    occt_excavation=args.occt,
                    fast_verify=args.fast_verify,
                    mlx_enabled=True,
                    top_n=args.top_n,
                )
            ]
    finally:
        if original_mlx_disable is None:
            os.environ.pop("ROCKBLOCKS_DISABLE_MLX", None)
        else:
            os.environ["ROCKBLOCKS_DISABLE_MLX"] = original_mlx_disable
        mlx_availability.cache_clear()

    speed_ratio: dict[str, float] | None = None
    if len(runs) == 2:
        mlx_on = next(run for run in runs if run["mlx_enabled"])
        mlx_off = next(run for run in runs if not run["mlx_enabled"])
        off_total = float(mlx_off["total_seconds"])
        on_total = float(mlx_on["total_seconds"])
        off_on_ratio = off_total / on_total if on_total > 0.0 else 0.0
        speed_ratio = {
            "off_on_total_time_ratio": round(off_on_ratio, 9),
            "mlx_on_speedup_vs_off": round(off_on_ratio, 9),
        }

    summary: dict[str, object] = {
        "input": str(input_path),
        "configuration": {
            "infinite_joints": args.infinite_joints,
            "occt_excavation": args.occt,
            "fast_verify": args.fast_verify,
            "compare_mlx": args.compare_mlx,
            "top_n": args.top_n,
        },
        "runs": runs,
        "mlx_speed_ratio": speed_ratio,
    }
    (output_directory / "benchmark_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False),
        encoding="utf-8",
    )
    (output_directory / "benchmark_report.md").write_text(
        _build_markdown(summary),
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "summary": str(output_directory / "benchmark_summary.json"),
                "report": str(output_directory / "benchmark_report.md"),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
