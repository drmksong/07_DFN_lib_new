"""Fast binary-search script to locate first k in 19..26 where brep diverges from m1."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import shutil
import time

from rockblocks.adapters.input.model_io import JsonModelReader
from rockblocks.api.public import _reconstruct_merged_finite, reconstruct
from rockblocks.application.paper_pipeline import load_paper_run_config


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    input_path = repo_root / "examples" / "example_hdcloudjnt_tundemo_204.json"
    out_root = repo_root / "out" / "_bisect_k"
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    cfg_full = load_paper_run_config(None)
    bundle = JsonModelReader().read_bundle(input_path)
    if not bundle.is_success or bundle.value is None:
        raise RuntimeError(f"Failed to read {input_path}: {bundle.diagnostics}")
    src_full = bundle.value.source_model

    lo, hi = 23, 26
    first_fail = None
    while lo <= hi:
        k = (lo + hi) // 2
        print(
            f"=== TESTING k={k} (lo={lo}, hi={hi}), {time.strftime('%Y-%m-%d %H:%M:%S')} ===",
            flush=True,
        )
        t0 = time.perf_counter()
        sub = replace(src_full, joints=src_full.joints[:k])
        r_m1 = _reconstruct_merged_finite(
            sub,
            cfg_full,
            output_directory=out_root / f"k{k}_m1",
            verify_result=False,
        )
        n1 = len(r_m1.candidate_system.blocks) if r_m1.candidate_system else None
        print(
            f"[k={k}] m1 done ({time.perf_counter()-t0:.1f}s): status={r_m1.status.value}, blocks={n1}",
            flush=True,
        )

        t1 = time.perf_counter()
        r_m2 = reconstruct(
            sub,
            cfg_full,
            output_directory=out_root / f"k{k}_brep",
            extraction_mode="brep",
        )
        n2 = len(r_m2.candidate_system.blocks) if r_m2.candidate_system else None
        ok = (
            r_m1.status.value == "success"
            and r_m2.status.value == "success"
            and n1 == n2
        )
        diags = [(d.code, d.message) for d in r_m2.diagnostics]
        print(
            f"[k={k}] brep done ({time.perf_counter()-t1:.1f}s): status={r_m2.status.value}, blocks={n2}, ok={ok}, diags={diags}",
            flush=True,
        )
        if ok:
            lo = k + 1
        else:
            first_fail = k
            hi = k - 1

    print(f"=== FIRST DIVERGENCE AT k={first_fail} ===", flush=True)


if __name__ == "__main__":
    main()
