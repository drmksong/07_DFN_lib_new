#!/usr/bin/env python3
"""Apples-to-apples Python vs. C++20 (-O3) benchmark across k=10, k=26, k=54."""

from __future__ import annotations

import argparse
import json
import shutil
import signal
import subprocess
import time
from pathlib import Path

from rockblocks.adapters.input.model_io import DloJsonModelReader
from rockblocks.application.config import Capabilities, RunConfig, ToleranceConfig
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.domain.verification import VerificationProfile
from rockblocks.geometry.backend.registry import create_geometry_backend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.repair.policy import RepairPolicy
from rockblocks.verification.reference_oracle import compute_reference_oracle

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = REPO_ROOT / "out" / "paper_verification" / "bench_py_vs_cpp"
CPP_CLI = REPO_ROOT / "cpp" / "build-occt" / "rockblocks_cli"

FULL_14 = (
    "input.source_model",
    "geometry.incidence",
    "geometry.self_intersections",
    "topology.edge_reversals",
    "topology.shell_closure",
    "topology.vertex_neighborhoods",
    "block.volumes",
    "block.connectedness",
    "block.shell_orientation",
    "system.duplicate_blocks",
    "system.interior_overlaps",
    "system.coverage",
    "system.volume_balance",
    "system.interface_consistency",
)

MODELS = [
    ("k10", BENCH_DIR / "bench_k10.json"),
    ("k26", REPO_ROOT / "examples" / "example_hdcloudjnt_tundemo_204.json"),
    ("k54", BENCH_DIR / "bench_k54_finite.json"),
]


def make_cfg() -> RunConfig:
    tol = ToleranceConfig(1e-9, 1e-9, 1e-12, 1e-12, 0.0, 1e-9, 1e-8)
    caps = Capabilities(False, True, True, True, True, True, True, True)
    return RunConfig(
        requested_capabilities=caps,
        tolerances=tol,
        normalization_policy=NormalizationPolicy("p0", False, False, False, True, False),
        repair_policy=RepairPolicy("p0-repair", False, 0, 0.0, ()),
        verification_profile=VerificationProfile("paper-p4", FULL_14, 100000),
        geometry_backend="python",
        save_checkpoints=False,
        maximum_trace_steps=200000,
    )


def run_cpp(model_path: Path, run_oracle: bool) -> dict:
    cmd = [str(CPP_CLI), "--input", str(model_path), "--verify"]
    if run_oracle:
        cmd.append("--oracle")
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def run_python(model_path: Path, tag: str, timeout_s: int, run_oracle: bool) -> dict:
    cfg = make_cfg()
    bundle = DloJsonModelReader().read_bundle(model_path)
    assert bundle.is_success, bundle.diagnostics
    src = bundle.value.source_model

    oracle_res = None
    if run_oracle:
        t0 = time.perf_counter()
        try:
            def _h_ora(signum, frame):
                raise TimeoutError("oracle timeout")
            signal.signal(signal.SIGALRM, _h_ora)
            signal.alarm(timeout_s)
            o = compute_reference_oracle(src.solid, src.joints)
            signal.alarm(0)
            oracle_res = {
                "blocks": o.expected_block_count,
                "bsp_cells": o.bsp_cell_count,
                "time_s": round(time.perf_counter() - t0, 3),
            }
        except TimeoutError:
            signal.alarm(0)
            oracle_res = {"timeout_s": timeout_s}

    t0 = time.perf_counter()
    try:
        def _h_brep(signum, frame):
            raise TimeoutError("brep timeout")
        signal.signal(signal.SIGALRM, _h_brep)
        signal.alarm(timeout_s)
        backend = create_geometry_backend(cfg).value
        pipe = ReconstructionPipeline(backend, BoundingBoxIndex())
        art_dir = BENCH_DIR / f"py_{tag}"
        shutil.rmtree(art_dir, ignore_errors=True)
        ctx = RunContext(
            f"bench-{tag}", cfg, FileArtifactStore(art_dir), LoggingEventSink(), CancellationToken()
        )
        res = pipe.run(src, ctx)
        signal.alarm(0)
        brep_res = {
            "status": res.status.value,
            "blocks": len(res.validated_system.candidate_system.blocks) if res.validated_system else 0,
            "total_s": round(time.perf_counter() - t0, 3),
        }
    except TimeoutError:
        signal.alarm(0)
        brep_res = {"timeout_s": timeout_s}

    return {"oracle": oracle_res, "brep": brep_res}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["k10", "k26", "k54"], choices=["k10", "k26", "k54"])
    ap.add_argument("--py-timeout", type=int, default=0, help="Optional per-stage Python timeout in seconds (0 = no timeout)")
    ap.add_argument("--no-oracle", action="store_true")
    args = ap.parse_args()

    results = {}
    for tag, path in MODELS:
        if tag not in args.models:
            continue
        print(f"\n================ {tag} ({path.name}) ================", flush=True)
        cpp_res = run_cpp(path, run_oracle=not args.no_oracle)
        print(f"[C++20] blocks={cpp_res['block_count']}, verify={cpp_res['verification_passed']}, "
              f"total={cpp_res['stage_durations_s']['total_s']:.3f}s "
              f"(verify={cpp_res['stage_durations_s'].get('verify_s', 0):.3f}s, "
              f"oracle={cpp_res['stage_durations_s'].get('oracle_s', 0):.3f}s)", flush=True)

        py_res = run_python(path, tag, timeout_s=args.py_timeout, run_oracle=not args.no_oracle)
        print(f"[Python] brep={py_res['brep']}, oracle={py_res['oracle']}", flush=True)
        results[tag] = {"cpp": cpp_res, "python": py_res}

    out_json = BENCH_DIR / "benchmark_results.json"
    out_json.write_text(json.dumps(results, indent=2))
    print(f"\nSaved full results to: {out_json}")


if __name__ == "__main__":
    main()
