// #import "@preview/elsearticle:1.0.0": *
#import "elsearticle-main/src/elsearticle.typ": *
#import "@preview/mitex:0.2.7": *

#let bf(a) = $bold(upright(#a))$

// #set par.line(numbering: "1")

#let abstract = [
  This paper presents a fault-tolerant framework for identifying 3D polyhedral rock blocks in finite discontinuity networks. The proposed method ensures topological completeness and uniqueness of the identified blocks, which is crucial for accurate modeling and analysis of rock mechanics problems.
]

#set text(weight: "extralight")

#show: elsearticle.with(
  title: "A Fault-Tolerant Framework for 3D Polyhedral Rock Block Identification: Guaranteeing Topological Completeness and Uniqueness in Finite Discontinuity Networks",
  authors: (
    (
      name: "M.K. Song",
      affiliation: "Department of Resource and Environmental Engineering, Hanyang University, 222 Wansimliro Seoul, South Korea",
      corr: "mksong@hanyang.ac.kr",
      id: "a",
    ),
    (name: "J.K. Lee",
      affiliation: "KICT, Ilsan, South Korea",
      corr: "jklee@kict.re.kr",
      id: "b"
    ),
    (
      name: "Sean S.W. Lee",
      affiliation: "Department of Resource and Environmental Engineering, Hanyang University, 222 Wansimliro Seoul, South Korea",
      corr: "seanlee@hanyang.ac.kr",
      id: "a"
    ),
  ),
  journal: "Journal of Computational Mechanics",
  abstract: abstract,
  keywords: ("3D polyhedral rock block", "finite discontinuity network", "topological completeness", "uniqueness"),
  format: "3p",
  // format: "review",
  line-numbering: true,
)

// #set par.line(numbering: "1")

= Introduction

- Engineering Problem: Identifying 3D polyhedral rock blocks in finite Discrete Fracture Networks (DFNs) is essential for underground stability assessment and discrete element modeling (DEM/DDA), yet extracting closed polyhedra alone does not guarantee a valid partition of the rock mass.
- Research Problem and Literature Trade-Offs: Existing methods face an unresolved trade-off—sequential slicing avoids topological crashes by assuming persistent cuts that cause exponential artificial over-fragmentation, whereas direct boundary-tracing methods preserve finite fracture shapes (such as elliptical discs) but lack automated topological auditing and self-healing against floating-point micro-gaps, dead-end fractures, and duplicate blocks.
- Research Objective: Develop and validate an open-source, fault-tolerant finite-joint block identification framework that separates candidate geometric reconstruction from independent topological verification and policy-controlled self-healing.
- Research Questions:
    - RQ1 (Soundness and Watertightness): How can consistent, closed, and watertight block boundaries be constructed from finite fractures without inadvertently sealing genuine rock bridges?
    - RQ2 (Deterministic Uniqueness and Partition Completeness): How can the resulting block partition be guaranteed invariant to input or traversal order while explicitly detecting missing, duplicate, or overlapping blocks?
    - RQ3 (Rock-Bridge and Internal-Fracture Preservation): How can finite-joint connectivity and non-separating internal fractures be preserved without generating zero-thickness phantom faces or artificial solver stiffness?
    - RQ4 (Excavation Carving, Solver Serialization, and Coverage Reporting): Can complex excavations, parent–child block lineage, and solver-neutral adjacency tables be produced reproducibly while separating valid, failed, unsupported, and uncertain outcomes?
- Core Contributions (Provisional):
    - Block-Level Soundness and Watertightness (완결성): A three-stage audit–heal–verify pipeline enforcing 2-manifold watertightness and topology-aware Euler–Poincaré closure through policy-controlled normalization—eliminating numerical micro-gaps without introducing artificial cuts.
    - Topological Uniqueness and Order Invariance (유일성): A deterministic tracing and bidirectional directed-edge cancellation mechanism paired with overlap checks, guaranteeing traversal-order invariance and zero duplicate or overlapping blocks.
	- Partition Completeness and Rock-Bridge Preservation (완전성): Independent domain-coverage gates and dangling-edge regularization that guarantee full-domain partition completeness (zero missing blocks) while preserving intact rock-bridge connectivity and non-separating internal fractures.
	- Verification Suite and Solver-Neutral Serialization (검증 및 해석 연동): A structured verification benchmark suite and compact binary serialization of solver-neutral adjacency tables and block properties, providing direct initial contact connectivity for downstream DEM/DDA simulations.
- Study Scope (Finalized): Complex excavation carving, block lineage tracking, solver-neutral serialization (RQ4), and four-way outcome/cost reporting are included as integral components of Section 4 to preserve engineering applicability.


#figure(
  image("images/fig1_system_architecture_v2.svg", width: 100%),
  caption: [Description of figure 1],
) <fig:1>


= Literature Review


2.1. Evolution of Discontinuity Modeling
- From Persistent Planes to Finite-Joint DFNs: Classical infinite-plane assumptions artificially over-fragment the rock mass and yield overly conservative stability estimates, motivating finite circular discs, planar polygons, and anisotropic Universal Elliptical Discs (UEDs) that capture natural joint termination and intact rock bridges.
- Geometric Fidelity vs. Topological Fragility: Increasing geometric realism sharply raises 3D intersection complexity, amplifying numerical and topological vulnerabilities during block reconstruction.

2.2. Paradigms in Three-Dimensional Block Identification

- Sequential Slicing Approach (SSA / Linear Programming): Bypasses explicit vertex–edge tracking via convex half-space subdivision (e.g., Boon et al., 2015), avoiding topological crashes at the cost of exponential artificial over-fragmentation and physical volume distortion that require post-hoc removal of fictitious joints.
- Element–Block Assembling Approach (EAA): Partitions the domain using extended surfaces and merges elementary sub-volumes (e.g., Zheng & Yu, 2019), but lacks dynamic self-healing when floating-point errors disconnect traces, leaving remnant fictitious interfaces that induce non-physical stiffness in DEM/DDA solvers.
- Block Tracing Approach (BTA): Directly constructs an explicit Boundary Representation (B-rep) from intersection traces, face loops, and polyhedral shells (e.g., Jafari et al., 2013; Tian et al., 2026), preserving true physical boundaries without artificial sub-blocks.

2.3. Critical Verification Gaps in Existing Literature

- Lack of Soundness and Watertightness Audits (Closure Completeness): Recent UED-based BTA frameworks focus on geometric conversion but omit explicit topological closure checks; tiny floating-point discrepancies along closely spaced traces create micrometer-scale gaps and open, non-manifold shells that cause solver crashes.
- Failure to Preserve Non-Separating Fractures and Rock Bridges: Dead-end (dangling) traces from non-persistent fractures terminating inside intact rock are either mishandled into zero-thickness phantom faces (causing fraudulent contact stiffness) or pruned in ways that erase real internal discontinuities and falsely bridge intact rock.
- Absence of Global Partition Completeness and Uniqueness Guarantees: Local reverse-edge pairing alone does not establish valid internal connectivity, zero interior overlap, full domain coverage, or one-to-one correspondence with true rock regions—leaving multi-plane intersections vulnerable to traversal-dependent duplicate or overlapping blocks.
- Rigid Topology Assumptions and Closed-Source Opacity: Imposing simple-polyhedron assumptions fails when excavations or nested fractures create hollow or ring-shaped (non-zero genus) blocks, while closed-source implementations and missing verification benchmarks hinder reproducible auditing.

2.4. Proposed Research Direction

- Verification-Oriented Architecture: Bridge these gaps by pairing high-fidelity finite-joint representation with a transparent pipeline that separates candidate generation, independent multi-tier acceptance gates, and traceable, policy-controlled self-healing.


#figure(
  image("images/fig2_topological_failure_modes_v2.svg", width: 100%),
  caption: [Description of figure 2],
) <fig:2>


= Methodology

3.1. Problem Formulation and Strict Numerical Policy

- Connectivity-Based Target Definition: Define valid rock blocks intuitively as the closed, connected rock volumes remaining inside the study domain after carving out all finite fractures, while explicitly stating supported joint shapes, boundary representations, and geometric degeneracies.
- Separation of Exact and Corrective Operations: Strictly isolate input-preserving geometric calculations from tolerance-based self-healing adjustments so that every geometric modification remains transparent, bounded, and traceable.

3.2. Base Geometric Processing and Topological Hierarchy (10–15%)

- Local 2D Plane Projection: Project 3D finite fractures onto their local 2D planes to compute analytical intersection traces cleanly and minimize 3D floating-point drift.
- Four-Tier B-Rep Hierarchy: Treat finite fractures and domain boundaries uniformly as cutting surfaces, organizing intersections into a clean hierarchy of vertices, directed edges, closed faces, and polyhedral shells.

3.3. Deterministic Tracing for Topological Uniqueness (40%)

- 2D Counter-Clockwise Face Loop Extraction: Sort intersection segments around shared vertices by minimum counter-clockwise angles on each local fracture plane to trace closed, non-overlapping polygon faces deterministically.
- 3D Spatial Right-Turn Shell Assembly: Stitch adjacent 2D faces into closed 3D polyhedral shells using consistent 3D spatial orientation (right-turn angle) rules.
- Bidirectional Edge-Cancellation Bucket (Uniqueness Guarantee): Collect every directed boundary edge into a tracking bucket and cancel exact opposite-direction edge pairs one-to-one; verifying that the bucket empties completely guarantees zero duplicate or missing candidate shells regardless of tracing order, diagnosing topological root causes rather than blindly deleting duplicate blocks.

3.4. Fault-Tolerant Audit and Self-Healing Engine (40%)

- Real-Time Topological and Watertightness Audit: Inspect every candidate block against topology-aware Euler–Poincaré closure rules and verify one-to-one reverse-edge pairing across shared faces before and after repair.
- Micro-Gap Vertex Snapping (Healing-A): Merge nearly coincident vertices within a strict physical tolerance to seal numerical micro-gaps without collapsing genuine narrow rock bridges.
- Dangling Edge Masking and Regularization (Healing-B): Iteratively mask dead-end edges and incomplete faces that cannot form closed loops in the block-tracing graph—eliminating zero-thickness phantom faces while retaining original internal fractures as non-separating attributes.
- Topology-Aware Acceptance of Higher-Genus Blocks: Evaluate ring- or tunnel-shaped blocks (#mi(`g \ge 1`)) using the generalized Euler–Poincaré relation rather than splitting them with artificial cut-surfaces, deferring any convex sub-meshing strictly to downstream solver adapters.

3.5. Excavation Carving and Solver Serialization (10%)

- Complex Excavation Subtraction: Integrate CAD Boolean subtraction (e.g., CadQuery/OpenCASCADE) to carve concave tunnels and stopes, automatically tagging newly exposed free faces and preserving block lineage.
- Solver-Neutral Adjacency Serialization: Export verified face-to-block adjacency tables and block properties into a compact binary format to provide direct initial contact connectivity for downstream DEM/DDA solvers.

3.6. Verification Suite, Experimental Design, and Open Decisions

- Falsifiable Hypotheses: Frame anticipated system behaviors as testable, falsifiable hypotheses rather than assuming guaranteed success upfront.
- Multi-Tier Acceptance Gates: Promote candidate blocks to a validated block system only after passing individual block watertightness checks, global volume conservation (explicitly separating total volume balance from hidden interior overlap and missing-block checks), fault-injection tests, and post-healing re-verification.
- Structured Verification Benchmark Cases: Evaluate the pipeline across five targeted verification suites:
    - _Canonical analytical partitions:_ Single and triple orthogonal or inclined persistent cuts, enclosed internal tetrahedra, and ultra-thin valid blocks near tolerance limits.
    - _Degeneracy and multi-intersection stress tests:_ Coplanar overlapping patches, multi-plane point intersections, and controlled micro-gap perturbations.
    - _Rock-bridge and internal-fracture tests:_ Non-persistent dead-end joints and narrow intact rock bridges that must remain unsplit.
    - _Invariance and coordinate-robustness tests:_ Randomized fracture input permutations, normal reversals, rigid translations/rotations, and large-coordinate offsets.
    - _Excavation and solver-readiness tests:_ Concave tunnel subtractions verifying valid higher-genus block preservation, free-face tagging, and parent–child block lineage.
- Explicit Open Decisions: Bound the study scope upfront by specifying open choices on exact overlap-checking algorithms, baseline comparison methods, tolerance thresholds, benchmark scale limits, and the feasible scope of formal mathematical proof.

3.7. Dual-Method Equivalence and End-to-End Engineering Integrity

- Target Partition Definition (Plain Engineering Basis): Given a bounded rock domain $Omega subset RR^3$ and a finite fracture set $cal(J) = {F_1, dots, F_m}$ with union $cal(F) = union.big_(j=1)^m F_j$, define the ground-truth block partition from the connected components ${C_1, dots, C_K}$ of $Omega backslash cal(F)$ as
  $ cal(P)^*(Omega, cal(J)) = { B_i^* = overline("int"(C_i)) mid(|) i = 1, dots, K }. $
  Taking the closure of each interior retains genuine 3D rock volumes while preserving non-separating internal fractures (rock bridges) without generating zero-thickness phantom faces.
- Bottom-Up B-Rep Convergence (Method 2, `M2`): Construct vertex $->$ edge $->$ face ($theta_"min"$) $->$ shell ($phi_"min"$) boundaries directly from finite fractures and enforce one-to-one opposite half-edge cancellation across every shared edge:
  $ sum_(f in S) partial f = 0 quad (e_(i j) + e_(j i) = 0). $
  Combined with the 4-pillar checks (positive signed volume $V_i > 0$, non-intersecting closed shells, disjoint interiors $"int"(B_i) inter "int"(B_k) = diameter$, and full-domain balance $sum V_i = V_Omega$), the resulting partition satisfies $cal(P)^("M2") = cal(P)^*$.
- Top-Down INF-Merge Convergence (Method 1, `M1`): Subdivide $Omega$ by the supporting infinite planes $cal(H) = {H_1, dots, H_m}$ ($F_j subset.eq H_j$) into convex elementary cells $cal(C) = {c_1, dots, c_M}$, forming a strict refinement $cal(C) prec.eq cal(P)^*$ with no fracture crossing any cell interior. Define adjacency merging strictly across virtual (non-fracture) shared faces $f_(a b) = c_a inter c_b$:
  $ c_a ~ c_b <==> "area"(f_(a b) inter cal(F)) = 0. $
  Merging equivalence classes under the transitive closure $~^*$ eliminates all virtual cuts while retaining only real finite-fracture and exterior boundaries, yielding $cal(P)^("M1") = { union.big_(c in [c]) c mid(|) [c] in cal(C) \/ (~^*) } = cal(P)^*$.
- Dual-Method Equivalence (Orthogonal Cross-Verification): Under exact geometry, both opposite algorithmic paths converge to the same invariant target:
  $ cal(P)^("M2") = cal(P)^* = cal(P)^("M1") ==> cal(P)^("M2") = cal(P)^("M1"). $
  Because their failure modes are orthogonal (`M2`: missing traces, open or duplicate shells; `M1`: unmerged virtual faces or erroneous merges across real fractures), achieving a 1:1 bijection (block count, volume, centroid, AABB, and boundary-role areas) provides strong evidence against accidental agreement on an invalid partition.
- Four Practical Integrity Pillars (From Theory to Usable Software): Link the theoretical equivalence directly to four operational guarantees demonstrating that the framework can be trusted in engineering workflows:
  - _Fail-safe abstention against silent errors:_ Near `float64` precision limits (ultra-thin slabs, acute wedges, extreme coordinate offsets), halt safely with `UNCERTAIN` or `UNSUPPORTED` rather than passing corrupted blocks to DEM/DDA solvers.
  - _Order and coordinate invariance (reproducibility):_ Produce identical block partitions under fracture input permutations, normal reversals, rigid rotations/translations, and work-origin centering.
  - _Self-diagnostic fault detection:_ Verify via adversarial fault injection (dropped blocks, overlapping cells, unclosed shells, and $Delta V = 0$ compensating swap faults) that the verification gate actively catches defects.
  - _Transparent auditing of shared components:_ Explicitly note that shared utilities (input parsing, volume calculation, and the verification engine) lie outside dual-method independence and are therefore independently anchored against analytical benchmarks (`T00`–`T06` and exact four-plane concurrence).
- Core Manuscript Claim: Integrating this dual-method equivalence proof with the four practical integrity pillars establishes end-to-end integrity across both theory and implementation, enabling reliable, solver-ready finite-joint rock block identification.


#figure(
  image("images/fig3_brep_topological_hierarchy_v2.svg", width: 100%),
  caption: [Description of figure 3],
) <fig:3>


#figure(
  image("images/fig4_deterministic_tracing_edge_cancellation_v2.svg", width: 100%),
  caption: [Description of figure 4],
) <fig:4>


#figure(
  image("images/fig5_self_healing_engine_workflow_v2.svg", width: 100%),
  caption: [Description of figure 5],
) <fig:5>



#figure(
  image("images/fig6_4pillar_verification_protocol_v2.svg", width: 100%),
  caption: [Four-pillar verification protocol separating candidate block generation, independent watertightness/coverage/non-overlap gates, fault injection, and approval control.],
) <fig:6>


#figure(
  image("images/fig7_solver_serialization_contact_search_v2.svg", width: 100%),
  caption: [Solver-neutral adjacency serialization workflow connecting verified polyhedral block partitions to downstream DEM/DDA contact initialization.],
) <fig:7>



= Results and Discussion

== Boundary Consistency and Block Validity (Soundness and Closure)

To evaluate whether the proposed framework consistently constructs closed, watertight, non-overlapping, and domain-complete 3D rock blocks from finite fracture networks (RQ1 and RQ3), we organize the Section 4.1 experiments across four explicitly defined capability profiles: the *Core (general-position)* profile (non-parallel intersections, single-shell blocks, strict input preservation), the *Degeneracy-Enabled* profile (coplanar overlay and multi-surface vertex/edge consolidation), the *Multi-Shell* profile (cavity containment for nested blocks), and the *Post-Approval Re-Embedding* stage (area-conserving fracture restoration on verified blocks). Every approved partition is checked both by the operational 14-check verification gate (`VerificationService`) and by an independent geometry verifier that reconstructs polyhedra from vertex coordinates to enforce a one-to-one spatial bijection against analytical regions. Table @tab:sec41_matrix defines each benchmark case, its active profile, its verified quantitative outcome, and its corresponding repository suite identifier for reproducibility. All 59 automated verification and fault-injection tests in this suite passed (0 failed, 0 skipped) under the `float64` Python geometry backend.

#let tab_sec41 = table(
  columns: (1.55fr, 1.05fr, 2.35fr, 0.95fr),
  inset: 4.5pt,
  align: (left, left, left, left),
  stroke: 0.5pt + luma(160),
  table.header(
    [*Benchmark Case*],
    [*Profile*],
    [*Key Verified Outcome*],
    [*Suite ID*],
  ),
  [Canonical & non-orthogonal cuts],
  [Core],
  [All blocks match analytical regions 1:1; non-orthogonal case yields 4 blocks ($0.045, 0.225, 0.275, 0.455$ m#super[3]), $C_4$ cycle, 14/14 PASS],
  [`SV-T00`–`T05`],
  [4-plane point & 3-plane line concurrence],
  [Core / Degeneracy],
  [Core safely rejects (`UNSUPPORTED`); Degeneracy yields 14 blocks (max err. $4.16 times 10^(-17)$ m#super[3]) and 6 columnar blocks (0 slivers)],
  [`SV-D01`, `D02`],
  [Fault-injection & compensating error],
  [Core (audit)],
  [Open, reversed, duplicate, missing, and compensating defects (exact $Sigma V = 1.000$ m#super[3]) are all blocked],
  [`UT-VER-001`–`009`],
  [Thin-slab thickness sweep ($10^(-1)$–$10^(-9)$ m)],
  [Core],
  [3 blocks exact down to $t = 10^(-8)$ m (rel. err. $5.02 times 10^(-9)$); $t lt.eq 3 times 10^(-9)$ m safely flagged `UNCERTAIN`],
  [`SV-T06`+],
  [Rock-bridge gap sweep ($10^(-1)$–$10^(-9)$ m, 0)],
  [Degeneracy],
  [Intact single block ($1.000$ m#super[3]) across all $g gt.eq 10^(-9)$ m; splits into 2 blocks only at true contact $g = 0$ m],
  [`SV-C01`–`C04`],
  [Acute-wedge angle sweep ($30 degree$–$10^(-5 degree)$)],
  [Core],
  [4 blocks preserved down to $3 times 10^(-5 degree)$ (rel. err. $2.04 times 10^(-10)$); $10^(-5 degree)$ safely flagged `UNCERTAIN`],
  [Sec. 4.1 sweep],
  [Bounded-repair policy guards],
  [Degeneracy],
  [Zero snapping in preservation mode; proposals exceeding $epsilon_"snap"$ or closing rock bridges rejected],
  [`SV-G01`–`G05`],
  [Enclosed tetrahedron cavity & 101-pt scan],
  [Core / Multi-Shell],
  [Core rejects (`UNSUPPORTED`); Multi-Shell yields $47/48 + 1/48 = 1.000$ m#super[3], 0 overlap/gap along diagonal],
  [`SV-M01`, `REG-001`],
  [Open 3-face fracture & 4-joint balance],
  [Multi-Shell + Re-Emb.],
  [Preserves 1 intact block ($1.000$ m#super[3]) with $0.375 "/" 0.375$ m#super[2] embedded; 4-joint residual $0.00$ m#super[2]],
  [`SV-M02`, `SV-E01`–`E04`],
)

#figure(
  tab_sec41,
  kind: table,
  caption: [Nomenclature, capability profiles, quantitative outcomes, and repository suite IDs for Section 4.1 verification (59/59 automated tests passed).],
) <tab:sec41_matrix>

=== Multi-Plane Concurrence Accuracy and Fault-Injection Audit

Multi-plane intersections (Fig.~@fig:2(c)) pose a fundamental numerical challenge in finite-precision geometry: even when four cutting planes coincide at one exact mathematical point $p^*$ with zero input error, solving the four distinct triple-plane combinations $binom(4, 3) = 4$ in `float64` produces separated intersection estimates. Fig.~@fig:8(a) sweeps the z-rotation angle $phi in [0 degree, 90 degree]$ (tilted $20 degree$ about $x$) on this exact four-plane concurrence model (`SV-D01`). Across generic orientations, the maximum pairwise vertex spread fluctuates on the order of machine epsilon ($epsilon_"mach" = 2.22 times 10^(-16)$ m; e.g., $1.86 times 10^(-16)$ m at $phi = 30 degree$, shown in the inset). Under the Core profile without multi-surface consolidation, both the rotated four-plane model and the three-plane collinear axis model (`SV-D02`) terminate safely with `UNSUPPORTED` (`UNSUPPORTED_MULTI_SURFACE_EVENT`). Enabling multi-surface consolidation merges all four planes into a single interior vertex ($gt.eq 4$ incident planes) and reproduces the exact 14-block volume profile ($6 times 1/48$, $6 times 5/48$, and $2 times 1/8$ m#super[3]\; $Sigma V = 1.000$ m#super[3]) with maximum relative error $6.66 times 10^(-16)$ ($lt.eq 3 epsilon_"mach"$) and maximum absolute error $4.16 times 10^(-17)$ m#super[3] across all 14 blocks (Fig.~@fig:8(b)).

Fig.~@fig:8(c)–(d) quantifies why scalar volume conservation cannot substitute for independent spatial auditing. In Fig.~@fig:8(c), a parametric compensating-error sweep places two blocks $[0, 0.5 + delta]$ and $[0.5 - delta, 1 - 2 delta]$ inside $[0, 1]^3$ ($delta in [0.02, 0.16]$ m; $delta = 0.10$ m reproduces canonical `UT-VER-006`). For every $delta > 0$, total volume equals $1.000$ m#super[3] identically ($|Sigma V - 1| = 0$, causing `volume_balance` to return `PASS`), yet the hidden interior overlap and missing void both equal $2 delta$ m#super[3] and are caught (`FAIL`) by the overlap and coverage checks at every tested $delta$. Fig.~@fig:8(d) reports the live 6$times$5 fault-injection audit matrix across valid, open-shell, reversed-face, duplicate-block, missing-half, and compensating-error models, confirming that no defective geometry passes all required gates.

#figure(
  image("images/fig8_multi_intersection_and_compensating_error.svg", width: 100%),
  caption: [Multi-plane concurrence accuracy and fault-injection verification (Table @tab:sec41_matrix): (a) measured `float64` maximum vertex spread among the four $C(4,3)$ triple-plane intersections of exact four-plane concurrence across rotation angle $phi in [0 degree, 90 degree]$ (inset: split vertices at $phi = 30 degree$, spread $1.86 times 10^(-16)$ m); (b) extracted 14-block volume profile $V_i$ overlaid on the analytical exact solution $V_i^*$ ($6 times 1/48$, $6 times 5/48$, and $2 times 1/8$ m#super[3]\; max relative error $6.66 times 10^(-16) lt.eq 3 epsilon_"mach"$\; inset: exploded 3D partition); (c) parametric compensating-error sweep where $|Sigma V - 1| = 0$ passes volume checking while overlap and missing void ($2 delta$) are caught across all $delta > 0$; (d) live 6$times$5 fault-injection audit matrix highlighting the compensating-error row (`Vol. = PASS`, `Overlap/Cover. = FAIL`).],
) <fig:8>

=== Length, Gap, and Dihedral-Angle Resolution Limits

Tolerance-based reconstruction faces an intrinsic trade-off when a single uniform snapping threshold is used (Fig.~@fig:2(a)): any fixed threshold $epsilon$ either collapses valid thin blocks ($t < epsilon$) or seals intact rock bridges ($g < epsilon$). To characterize the proposed input-preserving pipeline without arbitrary single-point tuning, Fig.~@fig:9 performs three live multi-decade parameter sweeps. Across 17 thin-slab thicknesses spanning $t in [10^(-9), 10^(-1)]$ m (Fig.~@fig:9(a)–(b)), the framework extracts all 3 blocks accurately down to $t = 10^(-8)$ m, with relative volume error $|V_"min" - t| \/ t$ scaling cleanly along the expected `float64` slope $-1$ ($O(epsilon_"mach") \/ t$): from $2.78 times 10^(-16)$ at $t = 10^(-1)$ m to $2.88 times 10^(-11)$ at $t = 10^(-6)$ m and $5.02 times 10^(-9)$ at $t = 10^(-8)$ m. At $t lt.eq 3 times 10^(-9)$ m, rather than collapsing the slab into 2 blocks, the predicate guard transitions safely to `UNCERTAIN`.

In the companion coplanar rock-bridge sweep (Fig.~@fig:9(c)), the intact single-block volume ($1.000$ m#super[3]) is preserved across all positive gaps from $g = 10^(-1)$ m down to $g = 10^(-9)$ m—avoiding the premature over-fragmentation exhibited by a uniform 5 μm snap baseline—and splits into 2 blocks only at exact geometric contact $g = 0$ m. Finally, Fig.~@fig:9(d) evaluates angular resolution via an acute-wedge dihedral-angle sweep from $theta = 30 degree$ down to $10^(-5 degree)$. Relative volume error again follows the $O(epsilon_"mach") \/ theta$ scaling law—exact ($0.0$) at $30 degree$ and $10 degree$, $4.10 times 10^(-13)$ at $0.01 degree$, and $2.04 times 10^(-10)$ at $3 times 10^(-5 degree)$ ($0.108''$)—before safely triggering the `UNCERTAIN` guard at $10^(-5 degree)$. Consistent with these geometric limits, bounded-repair policy tests (`SV-G01`–`G05`) confirm that zero snapping occurs in preservation mode, vertex-recomputation proposals exceeding the snap limit are rejected, and destructive bridge-closing proposals are blocked even at $0.1 epsilon_"snap"$.

#figure(
  image("images/fig9_micro_resolution_contrast.svg", width: 100%),
  caption: [Multi-decade geometric and numerical resolution sweeps (49 live engine evaluations; Table @tab:sec41_matrix): (a) thin-slab minimum block volume $V_"min"$ versus thickness $t in [10^(-9), 10^(-1)]$ m; (b) relative volume error $|V_"min" - t| \/ t$ following $O(epsilon_"mach") \/ t$ down to $t = 10^(-8)$ m before transitioning to the `UNCERTAIN` guard at $t lt.eq 3 times 10^(-9)$ m; (c) coplanar rock-bridge gap sweep preserving 1 intact block for all $g gt.eq 10^(-9)$ m and splitting only at exact contact $g = 0$ m (contrasted with a uniform 5 μm snapping reference); (d) acute-wedge dihedral-angle error following $O(epsilon_"mach") \/ theta$ down to $3 times 10^(-5 degree)$ with safe `UNCERTAIN` transition at $10^(-5 degree)$.],
) <fig:9>

=== Multi-Shell Cavities, Open 3D Rock Bridges, and Fracture Area Conservation

Fig.~@fig:10 evaluates nested containment and non-separating finite-fracture preservation (Fig.~@fig:2(b)). In the enclosed-tetrahedron cavity benchmark (`SV-M01`), four finite triangular fractures bound a tetrahedron ($1/48$ m#super[3]) completely inside $[0, 1]^3$. A single-shell assumption omits the inner cavity boundary and double-counts the cavity volume ($1.000 + 1/48 = 1.0208$ m#super[3], $+2.08\%$ overlap); accordingly, the Core profile rejects this input safely (`UNSUPPORTED_MULTIPLE_SHELLS`). Under the Multi-Shell profile (Fig.~@fig:10(a)), the host block subtracts the cavity shell ($47/48$ m#super[3]) to match exact total volume $1.000000$ m#super[3]. A live 101-point `point_in_block` scan ($Delta s = 0.01$ m) along the cube diagonal $(s, s, s)$ for $s in [0, 1]$ m (Fig.~@fig:10(b)) confirms strictly mutually exclusive classification across the analytical cavity interval $s in [0.25, 5/12]$ m (`0` doubly occupied points, `0` unassigned points).

Removing one triangular face (`BCD`) yields an open 3-face fracture network (`SV-M02`) with $0.375$ m#super[2] total area (Fig.~@fig:10(c)). Extending its three supporting planes infinitely—as in persistent-plane slicing—artificially over-fragments the intact rock mass into 8 blocks (volumes ranging from $1/64$ to $27/64$ m#super[3]), whereas prune-and-forget cleanup retains 1 block while erasing 100% of the internal fracture area. In contrast, combining Multi-Shell reconstruction with Post-Approval Re-Embedding preserves the single intact block ($1.000$ m#super[3]) and retains 100% of the internal triangle area ($0.375 "/" 0.375$ m#super[2], residual $0.00$ m#super[2]). Across the four-joint mixed-boundary area-balance test (`SV-E04`: shared, mixed, exposed, and exterior joints), Fig.~@fig:10(d) confirms exact area conservation: source area $4.50$ m#super[2] equals unique embedded area $2.50$ m#super[2] plus exterior excluded area $2.00$ m#super[2] with zero residual ($0.00$ m#super[2]).

#figure(
  image("images/fig10_cavity_bridge_embedding_contrast.svg", width: 100%),
  caption: [Multi-shell cavity containment, open 3D fracture partitioning, and area conservation (Table @tab:sec41_matrix): (a) Multi-Shell 3D cutaway of the enclosed tetrahedron cavity host ($47/48$ m#super[3]) and inner tetrahedron ($1/48$ m#super[3]) showing the diagonal scan line $(s, s, s)$ with entry/exit markers at $s = 0.25$ and $0.42$ m; (b) dual-track live 101-point `point_in_block` scan ($Delta s = 0.01$ m) separating host and inner membership across $[0.25, 5/12]$ m (`0` overlaps, `0` gaps); (c) equal-volume ($1.000$ m#super[3]) stacked comparison for the open 3-face fracture showing persistent-plane extension (1 column sliced into 8 artificial blocks) versus the proposed finite-joint partition (1 intact block retaining $0.375 "/" 0.375$ m#super[2] embedded area; inset: open 3-face geometry); (d) two-column stacked fracture area conservation for the four-joint mixed-boundary test ($2.50$ m#super[2] embedded vs. $2.00$ m#super[2] exterior excluded; source $4.50$ m#super[2], residual $0.00$ m#super[2]).],
) <fig:10>

== Order, Representation, and Transformation Invariance and Dual-Method Cross-Verification

A deterministic block-extraction pipeline must produce identical spatial partitions regardless of input ordering, surface orientation encoding, or rigid coordinate representation, and must verify completeness independently of any single tracing algorithm. Table @tab:sec42_invariance summarizes 41 invariance experiments together with the seven-case dual-method benchmark (`T00`–`T06`), visualized in Fig.~@fig:11.

#let tab_sec42 = table(
  columns: (2.3fr, 0.8fr, 2.7fr, 1.3fr),
  inset: 4.5pt,
  align: (left, center, left, left),
  stroke: (x, y) => 0.4pt + luma(160),
  [*Verification Family*], [*Trials*], [*Key Quantitative Outcome*], [*Suite ID*],
  [Joint input permutations (`T04`, `T05`)],
  [8],
  [100% adjacency match; max $|Delta V| = 0.0$ m#super[3]],
  [`SV-I01`],
  [Polygon loop start shifts (`T04`, `T05`)],
  [6],
  [100% adjacency match; max $|Delta V| = 0.0$ m#super[3]],
  [`SV-I02`],
  [Full & partial normal reversals],
  [6],
  [100% outward shells; max $|Delta V| = 0.0$ m#super[3]],
  [`SV-I03`],
  [Source-ID renaming (`T02`, `T05`)],
  [2],
  [100% provenance preserved; max $|Delta V| = 0.0$ m#super[3]],
  [`SV-I04`],
  [Length-scale sweep ($10^(-3)$–$10^(3)$ m)],
  [7],
  [8 blocks exact; max rel. err. $1.11 times 10^(-16) < epsilon_"mach"$],
  [`SV-R04`],
  [3D rotation sweep ($0 degree$–$330 degree$)],
  [12],
  [4 blocks preserved; rel. err. $2.44 times 10^(-16)$–$2.00 times 10^(-15)$],
  [`SV-R03`],
  [Origin shift ($10^(0)$–$10^(7)$ m)],
  [8],
  [Raw `UNCERTAIN` at $gt.eq 10^(4)$ m; centered valid to $10^(6)$ m],
  [`SV-R01`, `R02`],
  [Dual-method parity (`T00`–`T06`)],
  [7],
  [7/7 exact block counts; max $|Delta V| = 3.33 times 10^(-16)$ m#super[3]],
  [`M2` / `M3`],
)

#figure(
  tab_sec42,
  kind: table,
  caption: [Summary of invariance sweeps and canonical dual-method cross-verification (`M1`: top-down infinite-plane BSP + finite-extent merge; `M2`: bottom-up finite-joint B-Rep reconstruction).],
) <tab:sec42_invariance>

Across all 22 input-order and representation trials—covering joint permutations, polygon start-vertex shifts, full and partial normal reversals, and source-identifier renaming—both block counts and block-to-block adjacency graphs match 100% with bitwise-identical block volumes (max $|Delta V| = 0.0$ m#super[3], Table @tab:sec42_invariance). Scaling the three-cut domain `T04` across six orders of magnitude ($L in [10^(-3), 10^(3)]$ m, Fig.~@fig:11(a)) maintains relative dimensionless volume error strictly below machine epsilon ($0.0$ for $L lt.eq 0.1$ m and $1.11 times 10^(-16)$ for $L gt.eq 1$ m), while rotating the non-orthogonal benchmark `T05` through twelve 3D orientations ($phi in [0 degree, 330 degree]$, tilted $20 degree$ about $x$, Fig.~@fig:11(b)) keeps relative error within $2.4$–$20.0 times 10^(-16)$ ($1.1$–$9.0 times epsilon_"mach"$).

Fig.~@fig:11(c) characterizes coordinate cancellation under large rigid translations $Delta in [10^(0), 10^(7)]$ m (representative of UTM mine-survey coordinates). Without centering, the solver accepts offsets up to $10^(3)$ m and safely flags `UNCERTAIN_COORDINATE_RANGE` at $Delta gt.eq 10^(4)$ m. Enabling work-origin centering unlocks a $+1,000 times$ translation range through $Delta = 10^(6)$ m, where relative volume error grows linearly as $O(Delta dot epsilon_"mach")$ yet remains $1.51 times 10^(-10)$ at $10^(6)$ m—roughly $70 times$ below the verification tolerance ($epsilon_"vol" = 10^(-8)$). At $Delta = 10^(7)$ m (exceeding Earth's radius), input coplanarity quantization exceeds tolerance and the system terminates safely with `UNSUPPORTED` rather than producing corrupted blocks.

Finally, Fig.~@fig:11(d) establishes cross-verification parity across all seven canonical benchmarks (`T00`–`T06`, including the 1 μm thin-slab case `T06`) between two algorithmically orthogonal extraction engines: Method 1 (`M1`, top-down BSP half-space subdivision followed by coplanar finite-extent cell merging) and Method 2 (`M2`, bottom-up finite-joint B-Rep face and shell tracing). Because `M1` guarantees total-volume partitioning by construction (risk: erroneous coplanar merging) while `M2` tracks explicit finite intersection loops (risk: unclosed or missing shells), exact 1:1 block-count and volume agreement alongside `M2` passing all 14 verification gates guarantees both soundness (watertight, non-overlapping coverage) and completeness (neither over-fragmentation nor over-merging) up to unseparating internal fractures, which are closed separately by post-approval re-embedding (Fig.~@fig:10). All seven cases match exactly (`1, 1, 2, 1, 8, 4, 3` blocks) with maximum volume discrepancy $3.33 times 10^(-16)$ m#super[3].

#figure(
  image("images/fig11_invariance_and_dual_method.svg", width: 100%),
  caption: [Order, representation, and transformation invariance and dual-method parity (Table @tab:sec42_invariance): (a) six-decade length-scale sweep ($L in [10^(-3), 10^(3)]$ m, linear error scale showing exact `0.0` for $L lt.eq 0.1$ m and $1.11 times 10^(-16) < epsilon_"mach"$ above; 22 order/representation invariance trials summarized in Table @tab:sec42_invariance); (b) standalone full-circle 3D rotation sweep ($phi in [0 degree, 330 degree]$, tilted $20 degree$ about $x$) on the same $10^(-16)$ scale ($2.4$–$20.0 times 10^(-16)$, i.e., $1.1$–$9.0 times epsilon_"mach"$); (c) large-coordinate origin-shift recovery contrasting the uncentered baseline (`UNCERTAIN` at $Delta gt.eq 10^(4)$ m) against work-origin centering (unlocking $+1,000 times$ range through $10^(6)$ m, still $approx 70 times$ below $epsilon_"vol" = 10^(-8)$, and safely `UNSUPPORTED` at $10^(7)$ m due to input quantization); (d) log-log 1:1 volume parity across all `20` blocks of canonical benchmarks `T00`–`T06` including the 1 μm thin slab `T06` (7/7 exact block counts, max $|Delta V| = 3.33 times 10^(-16)$ m#super[3]).],
) <fig:11>

== Real-Scale Finite-DFN Reconstruction, Excavation Interaction, and Solver Serialization

Rock-bridge preservation and internal-fracture retention at the micro-scale were quantified in Section 4.1.2–4.1.3 (Fig.~@fig:9–Fig.~@fig:10), confirming zero false bridge closure down to $g = 10^(-9)$ m and 100% embedded area retention (`0.375 / 0.375` m#super[2]) for non-separating open 3D fractures. To test scalability, real-world degeneracy resilience, and downstream engineering utility, the pipeline is evaluated on the real-scale `tundemo_204` benchmark: a $20 times 20 times 20$ m (8,000.0 m#super[3]) rock mass intersected by 26 finite-extent fractures and excavated by an arched tunnel using the OpenCASCADE (`OCCT`) Boolean engine (Fig.~@fig:12(a)). The approved 557-block assembly includes `67` non-convex blocks—both tunnel-carved blocks and pure finite-joint concave blocks such as Block `#343` ($2.43$ m#super[3], zero excavation faces, $270 degree$ re-entrant dihedral edge, $V \/ V_"hull" = 0.77$), confirming geometry impossible under infinite-plane convex slicing.

Independent execution of `M1` and `M2` yields identical pre-excavation (`567 == 567` blocks) and post-excavation (`557 == 557` blocks) partitions passing all 14 verification gates. Across all 557 blocks spanning ten orders of magnitude in volume—from $4.22 times 10^(-8)$ m#super[3] slivers to $325.65$ m#super[3] intact blocks—Fig.~@fig:12(b) confirms 1:1 volume parity along $V_"M2" = V_"M1"$ (median relative difference $4.09 times 10^(-15)$, 95th percentile $6.37 times 10^(-14)$, maximum $1.52 times 10^(-12)$, total-volume difference $7.28 times 10^(-12)$ m#super[3]). Surface areas agree identically across all three boundary roles (Fig.~@fig:12(c); max $|Delta A| = 1.1 times 10^(-11)$ m#super[2]): `JOINT_INTERFACE` (6,409.86 m#super[2]), `ORIGINAL_EXTERIOR` (2,253.92 m#super[2]), and `EXCAVATION_FREE_FACE` ($663.45$ m#super[2] across `417` faces).

Critically, the cumulative fracture sweep $k in [2, 26]$ (Fig.~@fig:12(d)) demonstrates the practical diagnostic power of dual-method cross-verification. During development, an unguarded `float64` dihedral-angle noise of $+10^(-16)$ rad at a pinch edge caused `M2` at $k = 23$ to misclassify a valid separating face as a zero-angle slit and drop one block (`351` vs. `352` in `M1`)—an error that passed volume conservation alone. Dual-engine comparison immediately isolated $k = 23$; after enforcing face-ID exclusion and `angle_tolerance` filtering on $0 degree "/" 2 pi$ pinch pairings, both engines converged identically through $k = 26$ (`567 == 567`).

#figure(
  image("images/fig12_tundemo204_dual_method_parity.svg", width: 100%),
  caption: [Real-scale `tundemo_204` dual-method parity ($20 times 20 times 20$ m, 26 finite joints, arched `OCCT` tunnel): (a) clean boundary-only 4-color 3D render of the approved 557-block `M2` post-excavation model alongside isolated non-convex finite-joint Block `#343` ($2.43$ m#super[3], zero excavation faces, Z-buffer shaded 3D view showing the $270 degree$ concave notch and red re-entrant edge, $V \/ V_"hull" = 0.77$); (b) 1:1 log-log volume comparison across all 557 blocks spanning ten orders of magnitude (median relative difference $4.09 times 10^(-15)$, 95th percentile $6.37 times 10^(-14)$, maximum $1.52 times 10^(-12)$); (c) boundary-role total surface area parity across joint interfaces, exterior faces, and excavation free faces (`417` faces, $663.45$ m#super[2]); (d) cumulative fracture sweep $k in [2, 26]$ highlighting the pre-fix $k = 23$ defect (`351` vs. `352`) caught by cross-verification prior to final `567 == 567` convergence.],
) <fig:12>

Fig.~@fig:13 evaluates excavation lineage and concave tunnel carving. In `tundemo_204` (Fig.~@fig:13(a)), exact rock volume balance closes to zero residual (8,000.0 = 3,506.4 + 3,010.1 + 22.7 + 1,460.8 m#super[3]), with identical parent-to-child lineage between `M1` and `M2`: `458` unchanged blocks, `93` modified blocks, `3` split parents yielding `6` children, and `13` completely removed blocks ($18.3\%$ excavated volume). Across these classes, tunnel carving preferentially intersects larger blocks (median modified volume $7.37$ m#super[3] vs. $1.11$ m#super[3] unchanged). On the controlled oblique-joint benchmark `T05`, live concave horseshoe tunnel carving through `OCCT` (Fig.~@fig:13(b)) produces four valid watertight blocks with distinct excavation free-face and joint-cut provenance matching the analytical remaining volume exactly ($V = 0.89940$ m#super[3], $|Delta V| = 0.0$ m#super[3]).

For downstream DEM/DDA integration, the solver-neutral `rockblocks-json-npz` (`p4.v1`) bundle format was verified via full export–import round-trip tests across three scales: `T02` ($28.5$ KB, $2$ ms write), `T05+OCCT` ($85.8$ KB, $3$ ms write), and full `tundemo_204` ($4.07$ MB comprising `model.json`, binary `geometry.npz`, and `lineage.json`; $90$ ms write). All three bundles pass SHA-256 manifest integrity verification and restore vertex coordinates with zero round-trip drift ($max |Delta x| = 0.0$ m).

#figure(
  image("images/fig13_excavation_lineage_and_bundle.svg", width: 100%),
  caption: [Excavation lineage and concave carving verification: (a) equal-volume pre- versus post-excavation balance for `tundemo_204` (`458` unchanged, `93` modified, `3` split into `6` children, `13` removed / 1,460.8 m#super[3] excavated; residual $0.00$ m#super[3]); (b) Z-buffer shaded PyVista 3D view of live `OCCT` concave horseshoe tunnel carving through oblique `T05` blocks with tagged free faces (red) and internal oblique joints (teal), matching the exact remaining volume $0.89940$ m#super[3] ($|Delta V| = 0.0$ m#super[3]).],
) <fig:13>

== Computational Cost, Four-Way Diagnostic Coverage, and Verification Summary

Fig.~@fig:14 quantifies computational scaling, identifies pipeline bottlenecks, and reports verification outcomes across mutually exclusive diagnostic classes rather than a single pass/fail ratio. Along the `tundemo_204` prefix sweep $k in [2, 26]$ (Fig.~@fig:14(a)), `M1` and `M2` show comparable runtime through $k = 14$ (`63` blocks: $20.7$ s vs. $24.2$ s), after which `M2`'s bottom-up verification overhead diverges to $357.1$ s at $k = 26$ (`567` blocks) compared with $83.4$ s for `M1` ($4.3 times$ speedup). The detailed stage breakdown of `M2` at $k = 26$ ($364.3$ s total in the profiling run, Fig.~@fig:14(b)) isolates independent verification as the primary reconstruction bottleneck ($219.2$ s, $60.2\%$), followed by block tracing ($62.8$ s, $17.2\%$), vertex/edge construction ($29.3$ s, $8.1\%$), shell grouping ($24.3$ s, $6.7\%$), face tracing ($15.9$ s, $4.4\%$), and intersections/overhead ($12.8$ s, $3.5\%$).

End-to-end pipeline comparison including `OCCT` tunnel carving (Fig.~@fig:14(c)) confirms that 3D Boolean carving dominates wall-clock cost (1,353.7 s on `M1` vs. 3,494.3 s on `M2`, $2.6 times$ faster on `M1`), whereas metrics, VTK, and solver-bundle export remain negligible ($9.8$ s vs. $7.9$ s). These profiling results identify verification predicates and 3D Boolean carving as the primary targets for future native-code acceleration while preserving the exact `p4.v1` data contract.

Across `n = 134` structured paper-verification evaluations, the $4 times 4$ diagnostic confusion matrix (Fig.~@fig:14(d)) confirms `134/134` exact classification along the diagonal with zero misclassifications (`0` false approvals, `0` false failures):
- `SUCCESS` (`109` / $81.3\%$): Valid geometries passing all required watertightness, coverage, non-overlap, and area-balance gates.
- `FAIL` caught (`13` / $9.7\%$): Fault-injected defective models (including compensating-error sweeps where $Sigma V = 1.000$ m#super[3]) reliably blocked by independent spatial checks.
- `UNCERTAIN` (`8` / $6.0\%$): Near-tolerance edge cases—ultra-thin slabs ($t lt.eq 3 times 10^(-9)$ m), extreme acute wedges ($theta = 10^(-5 degree)$), and uncentered extreme translations—explicitly flagged instead of forced into false approvals or false failures.
- `UNSUPPORTED` (`4` / $3.0\%$): Out-of-scope inputs (Core-profile 4-plane concurrence, 3-plane collinear axis, enclosed cavity, and unavailable `OCCT`) refused upfront.

#figure(
  image("images/fig14_runtime_and_outcome_taxonomy.svg", width: 100%),
  caption: [Computational cost and diagnostic coverage summary: (a) reconstruction runtime scaling versus cumulative finite joints $k in [2, 26]$ for `M1` and `M2`; (b) detailed `M2` stage-by-stage timing breakdown at $k = 26$ ($364.3$ s), showing independent verification accounts for $60.2\%$ of reconstruction cost; (c) end-to-end pipeline comparison including `OCCT` tunnel carving (`M1`: $4.3 times$ faster reconstruction, $2.6 times$ faster carving); (d) $4 times 4$ expected-versus-observed diagnostic confusion matrix across `n = 134` evaluations (`134/134` exact diagonal, `0` misclassifications).],
) <fig:14>

#let tab_sec44 = table(
  columns: (1.2fr, 2.2fr, 2.1fr, 1.3fr),
  inset: 4.5pt,
  align: (left, left, left, left),
  stroke: (x, y) => 0.4pt + luma(160),
  [*Verification Tier*], [*Scope Covered*], [*Primary Evidence*], [*Status*],
  [Tier 1: Fast Unit & Regression],
  [Core topology, predicates, `T06` sliver, `REG-001` pinch fix],
  [`pytest` fast suite (`283` passed)],
  [`283/283 PASS`],
  [Tier 2: System & Invariance],
  [Multi-plane, micro-resolution, cavity, area balance, invariance, `OCCT`, `p4.v1` I/O],
  [Table @tab:sec41_matrix–Table @tab:sec42_invariance, Fig.~@fig:8–Fig.~@fig:11, Fig.~@fig:13],
  [`100% PASS`],
  [Tier 3: Real-Scale Parity],
  [`tundemo_204` (`26` joints, arched tunnel), `M1` vs. `M2`],
  [Fig.~@fig:12, Fig.~@fig:14 (`567 → 557` blocks)],
  [`14/14 PASS`, 1:1 parity],
)

#figure(
  tab_sec44,
  kind: table,
  caption: [Three-tier verification summary consolidating automated unit/regression testing, controlled system benchmarks, and real-scale dual-method parity.],
) <tab:sec44_summary>



= Conclusion


- Synthesis Against Research Questions: Interpret demonstrated findings directly against RQ1–RQ3 and initial expected answers, clearly distinguishing proven guarantees from empirical validation scope.
- Value of Separating Generation from Verification: Highlight why decoupling candidate block tracing from independent audit and policy-controlled self-healing prevents silent topological corruption in downstream DEM/DDA analyses.
- Sensitivity, Limitations, and Scope Boundaries: Examine sensitivity to snapping tolerances, verification bottlenecks in complex multi-surface degeneracies, and explicit boundaries of supported geometries.
- Future Work: Outline extensions to large-scale stochastic DFN benchmarks, high-performance native backend acceleration, generalized multi-shell and coplanar handling, and coupled hydro-mechanical excavation simulations.


#bibliography("latex/refs.bib",style:"latex/apa.csl")