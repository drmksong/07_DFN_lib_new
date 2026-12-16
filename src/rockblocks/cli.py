"""Command-line entry point for RockBlocks paper pipelines."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from rockblocks.application.paper_pipeline import (
    load_paper_run_config,
    run_paper_experiment,
)
from rockblocks.domain.enums import OperationStatus


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rockblocks-paper",
        description="Run the RockBlocks paper input-to-metrics-to-VTK pipeline.",
    )
    parser.add_argument(
        "input",
        type=Path,
        help="JSON or CSV model input",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Output directory",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Optional RunConfig JSON",
    )
    parser.add_argument(
        "--export-result-bundle",
        action="store_true",
        help="Also export the P4 JSON+NPZ result bundle",
    )
    parser.add_argument(
        "--qt-viewer",
        action="store_true",
        help="Open the optional PyQt6/pyvistaqt 3D viewer",
    )
    parser.add_argument(
        "--qt-run-app",
        action="store_true",
        help="Run the Qt application event loop after opening the viewer",
    )
    parser.add_argument(
        "--occt",
        action="store_true",
        help="Opt into the optional OCP/CadQuery excavation adapter",
    )
    parser.add_argument(
        "--infinite-joints",
        action="store_true",
        help="Partition rock mass with infinite joint planes (BSP oracle) before excavation",
    )
    extraction_group = parser.add_mutually_exclusive_group()
    extraction_group.add_argument(
        "--extraction-mode",
        choices=("brep", "infinite-merge"),
        default="brep",
        help="Candidate block extraction mode (default: brep)",
    )
    extraction_group.add_argument(
        "--infinite-merge",
        dest="extraction_mode",
        action="store_const",
        const="infinite-merge",
        help="Use finite-extent infinite-joint merge block extraction",
    )
    parser.add_argument(
        "--fast-verify",
        action="store_true",
        help="Use the lightweight fast_dev verification profile for development runs",
    )
    parser.add_argument(
        "--build-order",
        choices=("joints_then_tunnel", "tunnel_then_joints"),
        default=None,
        help="Order reconstruction joints and tunnel excavation",
    )
    embedding_group = parser.add_mutually_exclusive_group()
    embedding_group.add_argument(
        "--embed-fractures",
        dest="embed_fractures",
        action="store_true",
        help="Force fracture embedding for joints",
    )
    embedding_group.add_argument(
        "--no-embed-fractures",
        dest="embed_fractures",
        action="store_false",
        help="Skip fracture embedding",
    )
    parser.set_defaults(embed_fractures=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_paper_run_config(args.config)
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        parser.error(f"Could not load RunConfig: {exc}")

    result = run_paper_experiment(
        args.input,
        config,
        output_directory=args.output,
        export_result_bundle=args.export_result_bundle,
        launch_qt_viewer=args.qt_viewer,
        qt_run_app=args.qt_run_app,
        embed_fractures_after=args.embed_fractures,
        occt_excavation=args.occt,
        build_order=args.build_order,
        infinite_joints=args.infinite_joints,
        extraction_mode=args.extraction_mode,
        fast_verify=args.fast_verify,
    )
    if not result.is_success or result.value is None:
        payload = {
            "status": result.status.value,
            "failed_stage": None,
            "diagnostics": [
                {
                    "code": diagnostic.code,
                    "severity": diagnostic.severity.value,
                    "stage": diagnostic.stage,
                    "message": diagnostic.message,
                }
                for diagnostic in result.diagnostics
            ],
        }
        print(
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
            file=sys.stderr,
        )
        return 1

    pipeline = result.value
    payload = {
        "status": OperationStatus.SUCCESS.value,
        "failed_stage": pipeline.failed_stage,
        "stage_durations_s": dict(pipeline.stage_durations_s),
        "metrics_json": str(
            pipeline.artifact_directory / "paper_metrics" / "metrics.json"
        ),
        "metrics_csv": str(
            pipeline.artifact_directory / "paper_metrics" / "metrics.csv"
        ),
        "vtk_manifest": str(
            pipeline.artifact_directory / "vtk" / "visualization.vtm"
        ),
        "qt_viewer_started": pipeline.qt_viewer_started,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
