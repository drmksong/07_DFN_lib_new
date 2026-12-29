---
title: "Topology-Verified 3D Rock-Block Reconstruction from Finite Fracture Networks"
subtitle: "Lab Meeting Presentation (English · main_fjblock4 · 16:9 Landscape)"
date: 2026-12-29
layout: "16:9 landscape (left bullets + right single large figure)"
---

# Slide 1. Objective and Hard Topological Failure Modes

> **Key Message**: Extracting closed polyhedra alone does not guarantee a valid rock-block partition; recurring finite-precision and topological defects motivate this framework.

- **Research Objective**
  - Develop a verification-oriented 3D polyhedral rock-block reconstruction framework from finite planar polygonal fractures (Finite DFNs)
  - Prevent thin-slab collapse and intact rock-bridge distortion caused by heuristic uniform snapping or unverified self-healing
- **Hard Issues That Motivate This Work**
  - **Tolerance vs. precision dilemma**: Floating-point (`float64`) micro-gaps create open shells ($V - E + F \neq 2$), whereas a uniform snap threshold collapses valid thin slabs or seals intact rock bridges
  - **Multi-plane concurrence & pinch-edge ambiguity**: 4-plane point / 3-plane collinear intersections and `10⁻¹⁶ rad` angle noise cause missing, duplicate, or overlapping blocks
  - **Non-separating fractures & higher-genus ($g \ge 1$) topology**: Dangling edges, zero-thickness phantom faces, and through-tunnel toroidal transitions challenge single-shell assumptions
  - **Compensating-error blind spot**: Global volume conservation (`ΔV = 0`) can pass while internal overlap and missing void cancel each other out

![Fig. 2. Canonical topological failure modes in 3D finite-joint rock block modeling](images/fig2_topological_failure_modes_hybrid.png)

---

# Slide 2. Research Questions (RQ1–RQ4) and Scope

> **Key Message**: This study focuses on Layer 1—establishing and verifying the geometric and topological input contract (`p4.v1`) required by discontinuum solvers.

- **Research Questions**
  - **RQ1 (Soundness & Watertightness)**: Can watertight block boundaries be constructed without opt-in repair snapping while safely abstaining (`UNCERTAIN`/`UNSUPPORTED`) near `float64` precision limits?
  - **RQ2 (Determinism & Completeness)**: Can the partition be guaranteed invariant to input ordering, orientation encoding, and rigid transforms while catching missing, duplicate, overlapping, and compensating-error (`ΣV = 1.000 m³`) defects?
  - **RQ3 (Rock-Bridge & Internal-Fracture Preservation)**: Can intact rock bridges and non-separating internal fracture areas be preserved without phantom faces or area loss?
  - **RQ4 (Excavation, Serialization & Reporting)**: Can concave tunnel excavations, parent–child lineage, and integrity-checked solver-neutral bundles (`p4.v1`) be produced reproducibly with transparent four-way outcome reporting?
- **Explicit Scope Boundary**
  - **In scope (Layer 1)**: Verified geometric and topological input contract (`rockblocks-json-npz`, `p4.v1`)
  - **Out of scope (Layer 2)**: Contact mechanics, dynamic time-stepping, constitutive modeling, solver-specific mesh conditioning, and direct analytical handling of curved fractures

![Fig. 1. Overall system architecture and dual-method verification pipeline](images/fig1_system_architecture_v2.png)

---

# Slide 3. Methodology (1/2): Dual Engines, 4-Way Gate & Post-Processing

> **Key Message**: Pairing opposite reconstruction paths with an explicit four-way outcome contract eliminates silent topological defects.

- **Dual-Engine Role Separation**
  - **BRep (Primary / Standard)**: Bottom-up tracing via local 2D plane projection, CCW face tracing, and directed half-edge cancellation; creates edges/faces only where finite polygons meet
  - **BSP&Merge (Control / Oracle)**: Top-down supporting-plane BSP splitting followed by coplanar finite-extent cell merging; orthogonal failure modes, but worst-case $O(k^3)$ intermediate cell growth
- **Four-Way Outcome Rule (`ε = 10⁻⁹ m`, `ε_θ = 10⁻⁹ rad`)**
  - **`SUCCESS`**: All 14 required checks pass → post-approval workflows proceed
  - **`FAIL`**: Definite defect detected (overlap, open shell, invalid volume)
  - **`UNCERTAIN`**: Indeterminate predicate inside `(ε, 10ε]` or uncentered coordinates `> 10⁴ m` → abstain instead of forcing pass/fail
  - **`UNSUPPORTED`**: Input outside active profile → rejected explicitly without silent distortion
- **Post-Approval Pipeline**
  - Re-embed non-separating internal cracks (`EmbeddedFracturePatch`)
  - Post-verification OCCT concave tunnel carving with boundary-role tags and parent–child lineage
  - SHA-256-verified `p4.v1` bundle (`BundleResultReader` + abstract `SolverAdapter` protocol)

---

# Slide 4. Methodology (2/2): 4 Verification Pillars & 14 Checks

> **Key Message**: Only candidates passing all 14 independent checks inside `VerificationService` are promoted to `ValidatedBlockSystem`.

- **Pillar 1. Input & Geometry Integrity (3 checks)**
  1. **Source schema/bounds**: Input schema validity and coordinate bounds
  2. **V–E–F incidence**: Vertex–edge–face incidence consistency
  3. **Self-intersections**: Detection of self-intersecting faces/edges
- **Pillar 2. Topology & Closure Audit (3 checks)**
  4. **Edge reversals**: Opposite-direction pairing of shared half-edges ($e_{ij} + e_{ji} = 0$)
  5. **Pinch-aware shell closure**: Closed shells accounting for multi-pair pinch edges
  6. **Manifold vertex neighborhoods**: Valid manifold neighborhoods around vertices
- **Pillar 3. Individual Block Validity (3 checks)**
  7. **Positive signed volume**: Strictly positive signed volume ($V > 0$)
  8. **Connectedness**: Single connected block interior/boundary
  9. **Outward/inward shell orientation**: Consistent outer and inner-cavity normals
- **Pillar 4. Global Partition Integrity (5 checks)**
  10. **Duplicate blocks**: Detection of duplicated polyhedra
  11. **Interior overlaps**: Pairwise interior-volume overlap checks
  12. **1:1 coverage bijection**: Complete, exclusive domain coverage
  13. **Volume balance**: Global volume conservation ($\sum V_i = V_{\text{domain}}$)
  14. **Interface consistency**: Shared face consistency across adjacent blocks

![Fig. 6. Independent 14-check four-pillar verification protocol](images/fig6_4pillar_verification_protocol_v2.png)

---

# Slide 5. Results (1/3): Foundational Tests & Dual-Engine Parity

> **Key Message**: Real-scale `tundemo_204` evaluation confirms exact 1:1 spatial and adjacency-graph isomorphism between BRep and BSP&Merge.

- **Foundational & Invariance Verification**
  - Unit/regression: `283/283` passed · System/fault-injection: `59/59` passed · Invariance trials: `49` (`|ΔV| = 0.0 m³`)
  - Preserves thin slabs (`10⁻⁸ m`), rock-bridge gaps (`10⁻⁹ m`), and acute wedges (`3×10⁻⁵°`); safely abstains near `float64` limits
- **`tundemo_204` Dual-Engine Parity (26 finite joints, arched tunnel)**
  - Pre-excavation `567 == 567` → post-excavation `557 == 557` (67 non-convex blocks, e.g., Block #343, `V/V_hull = 0.77`)
  - 3D centroid Hungarian matching: **exact adjacency isomorphism `1,442 / 1,442`**
  - Median relative volume error `4.23×10⁻¹⁵` (max `1.52×10⁻¹²`); median centroid distance `4.78×10⁻¹⁵ m`
- **Practical Value of Cross-Verification**
  - Caught a subtle `10⁻¹⁶ rad` pinch-edge bug at `k = 23` (351 vs. 352) missed by volume conservation alone

![Fig. 12. Real-scale tundemo_204 dual-method parity and non-convex Block #343](images/fig12_tundemo204_dual_method_parity.png)

---

# Slide 6. Results (2/3): Runtime Profiling & 4-Way Outcome Census

> **Key Message**: In the excavation stage, Python-based 14-check re-verification (97.5%)—not OCCT Boolean carving (19.8 s)—dominates runtime.

- **Reconstruction Runtime (`k = 26`, 567 blocks)**
  - BRep `357.1 s` (stage profile `364.3 s`: geometry `145.1 s` [39.8%] + verification `219.2 s` [60.2%]) vs. BSP&Merge `83.4 s`
  - BRep remains primary because BSP&Merge scales up to $O(k^3)$ intermediate convex cells at higher fracture counts
- **Tunnel Carving & Re-Verification (`main_fjblock4`)**
  - Total excavation stage: BRep **`784.1 s`** vs. BSP&Merge `889.8 s` (BRep **1.13× faster**)
  - Pure OCCT Boolean carving: BRep **`19.8 s`** vs. BSP&Merge `22.0 s`
  - Post-carving 14-check re-verification: BRep **`764.3 s`** vs. BSP&Merge `867.7 s` (**97.5%** of stage)
  - Bundle/metrics export: `7.9 s` vs. `9.9 s`
- **Diagnostic Outcome Census (`n = 134` conformance tally)**
  - `SUCCESS` **109 (81.3%)** · `FAIL` **13 (9.7%)** · `UNCERTAIN` **8 (6.0%)** · `UNSUPPORTED` **4 (3.0%)**

![Fig. 14. Computational cost profiling and four-way outcome census](images/fig14_runtime_and_outcome_taxonomy.png)

---

# Slide 7. Results (3/3): External Comparison & Excavation Lineage

> **Key Message**: Exact agreement on persistent planes confirms baseline correctness, while finite-extent OCCT carving eliminates virtual cuts and preserves full lineage.

- **External Comparison (*UnBlocks*<sub>*gen*</sub> v1.0, C++/Coin-OR CLP)**
  - **Stage 1 (5 persistent baselines)**: Exact match across all cases (`tundemo_204`: **`747 == 747`**, `8,000.0 m³`)
  - **Stage 2 (restore finite extents)**: Removes **180 virtual cuts** (`747 → 567`, `−24.1%`) and preserves intact rock bridges
  - **Stage 3 (arched tunnel)**: Identical excavated volume (`1,460.8 m³`) — Ours `557` blocks (lineage + role tags) vs. *UnBlocks*<sub>*gen*</sub> `1,103` convex wedges (`+47.7%`)
- **Excavation Lineage & `p4.v1` Serialization**
  - Identical BRep/BSP&Merge lineage: `458` unchanged, `93` modified, `3 → 6` split, `13` removed (volume residual `0.00 m³`)
  - `tundemo_204` bundle (`4.07 MB`, `90 ms` write): SHA-256 verified, zero round-trip coordinate drift (`0.0 m`)

![Fig. 13. Excavation lineage and concave tunnel carving verification](images/fig13_excavation_lineage_and_bundle.png)

---

# Slide 8. Implications, Limitations & Conclusion

> **Key Message**: Integrating input preservation, dual-engine cross-verification, the 14-check gate, and `p4.v1` contracts delivers end-to-end integrity for finite-DFN block reconstruction.

- **Engineering Implications**
  - **Direct identification of tunnel-exposed blocks**: `99` blocks (`17.77%`, `3,032.830 m³` = `46.38%` of remaining rock) touch `EXCAVATION_FREE_FACE` (`417` faces, `663.45 m²`) without virtual splitting
  - **Transparent reliability reporting**: Four-way outcome contract (`n = 134`) surfaces failure, uncertainty, and unsupported limits explicitly
  - **Clean Layer 1 ↔ Layer 2 separation**: `SolverAdapter` defines an abstract protocol; small-block merging and dynamics remain downstream
- **Limitations & Future Work**
  - Python verification predicates account for `97.5%` of excavation-stage time → **C++/Rust native acceleration** is the top priority
  - Empirical crossover benchmarks for dense networks (`k > 50`) remain future work
  - Direct analytical handling of curved fractures and concrete Layer 2 solver adapters left to future work
- **Conclusion**
  - Quantitative evidence (`283/283`, `59/59`, `49` invariance trials, `1,442/1,442` adjacency isomorphism) and public code (`https://github.com/drmksong/FJN-RockBlock`) establish a trustworthy geometric and topological foundation for discontinuum modeling
