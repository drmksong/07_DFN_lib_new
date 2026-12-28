# RockBlocks

RockBlocks is a verification-oriented Python framework for reconstructing and auditing three-dimensional rock blocks from finite planar polygonal fracture networks.

## Features

- Bottom-up BRep reconstruction and complementary BSP&Merge verification
- Independent 14-check geometric and topological verification
- Explicit SUCCESS, FAIL, UNCERTAIN, and UNSUPPORTED outcomes
- Profile-controlled normalization and bounded-repair guards
- OCCT excavation carving with parent-child lineage
- Solver-neutral `rockblocks-json-npz` result bundles
- Reproducible manuscript figures and spatial-parity checks

## Requirements

- Python 3.11 or newer
- NumPy 1.24 or newer
- Optional CadQuery/OCP support for OCCT excavation workflows

## Installation

```bash
python -m pip install -e .
```

For project development and validation, use the existing `dlo-cq` conda environment and run Python commands through `conda run -n dlo-cq ...`.

## Command-Line Entry Point

```bash
rockblocks-paper --help
```

The paper workflow is configured through the JSON input bundle expected by the CLI.

## Result Bundle Format

Each `rockblocks-json-npz` bundle contains:

- `manifest.json`: schema version and SHA-256 digests
- `model.json`: topology, interfaces, boundary roles, and verification metadata
- `geometry.npz`: typed float64 coordinates and integer index arrays
- Optional `embedding.json`: embedded-fracture records
- Optional `lineage.json`: excavation parent-child lineage

Bundle readers validate the manifest and stored digests before importing geometry. A successful read restores stored approval metadata; it does not rerun verification.

## Reproduction

Representative scripts are stored in `scripts/`.

```bash
conda run -n dlo-cq python scripts/verify_spatial_parity_204.py
conda run -n dlo-cq python scripts/generate_fig14_scientific.py --render-only
```

The manuscript source and publication figures are under `05. FinJointDFN/typst/`.

## Tests

```bash
conda run -n dlo-cq pytest
```

## License

See `LICENSE`. The checked-in file is an MIT license draft pending final copyright-holder confirmation before publication.
