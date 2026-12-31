// Revised manuscript incorporating the 2026-12-21 direction audit
// (Original main_fjblock.typ is preserved unchanged.)
#import "elsearticle-main/src/elsearticle.typ": *
#import "@preview/mitex:0.2.7": *

#let bf(a) = $bold(upright(#a))$

#let abstract = [
  Identifying 3D polyhedral rock blocks in finite Discrete Fracture Networks (DFNs) is essential for underground stability assessment and discontinuum numerical modeling approaches (such as the Discrete Element Method, DEM, and Discontinuous Deformation Analysis, DDA), yet extracting closed polyhedra alone does not guarantee a valid, non-overlapping partition of the rock mass. This paper presents a verification-oriented, fault-tolerant framework for 3D polyhedral rock block identification from finite planar polygonal fractures. Rather than relying on heuristic uniform snapping or unverified self-healing that can silently distort thin slabs or seal intact rock bridges, the framework enforces an explicit input-preserving policy (opt-in repair disabled by default; deterministic, logged normalization limited to the Degeneracy-Enabled profile) decoupled from an independent 14-check, four-pillar verification gate. The primary finite-extent reconstruction engine (BRep) constructs boundary-representation (B-Rep) blocks bottom-up using local 2D plane projection, deterministic counter-clockwise face tracing, 3D dihedral-angle shell stitching, and directed half-edge cancellation; an optional top-down BSP&Merge engine—performing supporting-plane binary space partitioning (BSP) followed by finite-extent coplanar cell merging—serves as a complementary cross-verification oracle on benchmarks and high-risk models. Post-approval workflows perform area-conserving re-embedding of non-separating internal fractures, CAD Boolean excavation carving with parent–child lineage tracking, and SHA-256-verified solver-neutral JSON+NPZ serialization. Across controlled analytical, degeneracy, invariance, and fault-injection benchmarks and a real-scale 26-joint arched-tunnel benchmark (Tunnel-26; 567 → 557 blocks with verified 1:1 spatial and adjacency-graph parity between BRep and BSP&Merge, 1,442/1,442 neighbor pairs, max relative volume difference $1.52 times 10^(-12)$), the framework demonstrates end-to-end geometric and topological integrity as a solver-neutral preprocessing foundation.
]

#set text(weight: "extralight")

#show: elsearticle.with(
  title: "Topology-Verified 3D Rock-Block Reconstruction from Finite Fracture Networks",
  authors: (
    (
      name: "M.K. Song",
      affiliations: ("a",),
    ),
    (
      name: "J.K. Lee",
      affiliations: ("b",),
    ),
    (
      name: "C. Carranza-Torres",
      affiliations: ("c",),
    ),
    (
      name: "Sean S.W. Lee",
      affiliations: ("a",),
      corresponding: true,
      email: "seanlee@hanyang.ac.kr",
    ),
  ),
  affiliations: (
    a: "Department of Earth Resources and Environmental Engineering, Hanyang University, 222 Wangsimni-ro, Seongdong-gu, Seoul, South Korea",
    b: "KICT, Ilsan, South Korea",
    c: "Department of Civil Engineering, University of Minnesota, Duluth Campus, Duluth, MN 55812, USA",
  ),
  journal: "Computers and Geotechnics",
  abstract: abstract,
  keywords: (
    "3D polyhedral rock block",
    "finite discontinuity network",
    "topological verification",
    "dual-method equivalence",
    "discontinuum modeling preprocessing",
    "discrete fracture network (DFN)",
  ),
  format: "3p",
  // format: "review",
  line-numbering: true,
)

#set par(spacing: 0.65em)   // 기본 1.75em → 0.8em~1.0em 정도가 일반 학술지 느낌
//
// 1. 인용문에서 바깥 괄호만 제거하는 함수
#let bare-cite(key) = {
  show regex("^\(|\)$"): none
  cite(key)
}

// 2. (e.g., ...) 형태로 묶어주는 함수
#let eg-cite(..keys) = {
  [(e.g., #keys.pos().map(bare-cite).join("; "))]
}

= Introduction

Identifying 3D polyhedral rock blocks formed by intersecting discontinuities is a foundational preprocessing step for underground stability assessment, keyblock analysis, and discontinuum numerical modeling approaches (such as the Discrete Element Method, DEM, Discontinuous Deformation Analysis, DDA, and emerging block-based methods). However, generating visually plausible closed polyhedra does not guarantee a physically valid partition of the rock mass: subtle floating-point discrepancies, degenerate multi-plane intersections, non-penetrating internal fractures, and nested cavities can produce open shells, overlapping blocks, missing voids, or falsely severed rock bridges that silently corrupt downstream mechanical simulations.

Existing block-identification paradigms address this challenge through fundamentally different design priorities. Sequential slicing and linear-programming approaches #eg-cite(<Boon2015>) avoid fragile vertex–edge topology by partitioning the domain with persistent half-spaces, preserving convex block sets and assigning intact-rock strength to virtual extensions. Direct boundary-representation (B-Rep) and tracing approaches #eg-cite(<Jafari2013>, <Tian2026>) instead aim to follow true finite-joint boundaries without introducing extended fictitious cuts, yet they typically lack independent topological closure auditing, global non-overlap verification, and explicit abstention mechanisms near finite-precision limits. Moreover, uniform tolerance-based snapping or eager small-block merging performed during block extraction blurs the boundary between geometric ground truth and solver-specific simplification, making it difficult to verify whether a missing rock bridge or altered slab originates from the input fracture network or from the preprocessor itself.

The objective of this study is to develop and validate a publicly available, verification-oriented framework for 3D polyhedral rock block identification from *finite planar polygonal fractures*. Rather than promoting unconditional heuristic repair, the framework separates input-preserving reconstruction (opt-in repair disabled by default; deterministic normalization explicitly scoped by profile) from independent multi-tier auditing, policy-guarded opt-in bounded repair, and explicit four-way diagnostic reporting (SUCCESS, FAIL, UNCERTAIN, UNSUPPORTED). As the primary finite-extent reconstruction path, a bottom-up boundary-representation engine (BRep) operates standalone behind a 14-check verification gate; for benchmark validation and high-risk auditing, an optional top-down BSP&Merge engine—using supporting-plane binary space partitioning (BSP, recursively splitting the domain along infinite fracture planes into convex cells) followed by finite-extent coplanar cell merging—provides a complementary cross-verification oracle. The study addresses four research questions:

- *RQ1 (Soundness and Watertightness):* Can closed, watertight block boundaries be constructed from finite planar polygonal fractures under an explicit input-preservation policy (zero opt-in repair snapping)—without introducing artificial cuts or distorting geometry—while safely abstaining (UNCERTAIN / UNSUPPORTED) near float64 precision limits?
- *RQ2 (Deterministic Uniqueness and Partition Completeness):* Can the resulting block partition be guaranteed invariant to input ordering, orientation encoding, and rigid coordinate transforms while explicitly detecting missing, duplicate, overlapping, or compensating-error defects?
- *RQ3 (Rock-Bridge and Internal-Fracture Preservation):* Can intact rock bridges and non-separating internal fractures be preserved without generating zero-thickness phantom faces or losing fracture surface area?
- *RQ4 (Excavation Carving, Solver Serialization, and Outcome Reporting):* Can complex concave excavations, parent–child block lineage, and integrity-checked solver-neutral adjacency bundles be produced reproducibly while separating valid, failed, uncertain, and unsupported outcomes?

The core contributions of this paper are fourfold:

- *Block-Level Soundness and Strict Input Preservation:* A decoupled reconstruction–verification pipeline enforcing 2-manifold (and pinch-aware) watertightness and generalized Euler–Poincaré closure with opt-in repair disabled by default (deterministic, logged normalization confined to the Degeneracy-Enabled profile), isolating any bounded repair strictly behind explicit opt-in policy guards.
- *Deterministic Uniqueness and Complementary Cross-Verification:* A directed half-edge cancellation mechanism paired with deterministic angular tracing and an optional top-down BSP&Merge oracle, ensuring traversal-order invariance and providing direct mathematical and empirical equivalence evidence against silent topological defects.
- *Partition Completeness and Rock-Bridge Preservation:* Independent global coverage and non-overlap gates coupled with dangling-edge masking and post-approval re-embedding of embedded fracture patches, preserving intact rock-bridge connectivity and exact fracture surface area without phantom faces.
- *Independent Verification, Excavation Lineage, and Solver-Neutral Serialization:* A reproducible benchmark suite, live OpenCASCADE (OCCT) concave excavation carving with parent–child lineage tracking, four-way diagnostic reporting, and a SHA-256-verified solver-neutral JSON+NPZ bundle delivering pre-verified $O(1)$-indexed topological contact adjacency as a solver-independent geometric and topological foundation for downstream discontinuum solvers.

All four research questions—including excavation carving, lineage tracking, solver-neutral serialization, and four-way cost/outcome reporting (RQ4)—are evaluated within the scope of Sections~@sec:method–@sec:results. Accordingly, contact-mechanics simulation, dynamic time-stepping, constitutive modeling, and solver-specific mesh conditioning (Layer 2)—along with direct analytical handling of curved fracture boundaries (e.g., elliptical discs without polygonal discretization)—are explicitly outside the scope of this study; the present work establishes and verifies the prerequisite geometric and topological input contract upon which downstream discontinuum solvers rely.

#figure(
  image("images/fig1_system_architecture_v4.svg", width: 100%),
  caption: [Overall system architecture of the proposed verification-oriented 3D polyhedral rock block identification framework. Panel (a) illustrates the bottom-up BRep reconstruction engine (primary finite-extent path) alongside the top-down supporting-plane BSP&Merge engine (optional dashed oracle for cross-verification). Panel (b) summarizes the independent 14-check four-pillar verification gate, four-way diagnostic reporting (SUCCESS, FAIL, UNCERTAIN, UNSUPPORTED), and downstream post-approval workflows including fracture re-embedding, OCCT excavation carving with lineage tracking, and solver-neutral serialization (bundle schema version p4.v1).],
  placement: auto,
) <fig:1>


= Literature Review

== Evolution of Discontinuity Modeling

Classical rock-block modeling represented discontinuities as persistent infinite planes dividing the rock mass into strictly convex polyhedra #eg-cite(<Goodman1985>). While computationally tractable, persistent-plane assumptions omit finite fracture termination and intact rock bridges. To capture more realistic fracture geometry and persistence, subsequent discrete fracture network (DFN) and block-identification studies introduced finite circular discs #eg-cite(<Baecher1977>, <Yu2009>), planar polygonal representations #eg-cite(<Dershowitz1988>), and, more recently, anisotropic Universal Elliptical Discs (UEDs) #eg-cite(<Zheng2022>, <Tian2026>). Increasing geometric realism, however, raises the complexity of 3D intersection computation and magnifies numerical and topological fragility during block reconstruction #eg-cite(<Boon2015>, <Zheng2016>, <Zheng2019>). Accordingly, this study adopts *finite planar polygonal fractures*—including polygonal discretizations of circular or elliptical discs—as the canonical input representation, enabling rigorous topological verification under planar geometry.

== Paradigms in Three-Dimensional Block Identification

Existing 3D block-identification approaches fall broadly into three paradigms, each optimizing a different balance between geometric fidelity, numerical robustness, and downstream solver coupling.

*Sequential Slicing Approach (SSA / Linear Programming, LP):* #cite(<Boon2015>, form: "prose") bypass fragile explicit vertex–edge tracking by representing blocks purely via planar half-space inequalities and linear programming. Non-persistent joints are extended across convex blocks while assigning intact-rock mechanical strength to the virtual extensions, and introducing larger fractures sequentially mimics geological genesis. With bounding-sphere pruning, this face-only paradigm achieves approximately linear runtime scaling—reducing block-generation time by more than an order of magnitude past 20,000 blocks—and integrates naturally with analytic-centre DEM contact detection. Rather than a defective alternative, SSA represents a *convex virtual-extension paradigm* that prioritizes DEM numerical stability and implementation simplicity. By contrast, when an application requires the *exact finite-fracture partition*—preserving non-convex notches, physical rock bridges, and explicit internal cracks without virtual extensions—a direct boundary-preserving representation is needed. Notably, the optional BSP&Merge oracle in our framework leverages the numerical robustness of supporting-plane binary space partitioning, then removes virtual faces purely geometrically via equivalence-class merging so that it shares none of the tracing failure modes of BRep.

*Element–Block Assembling and Virtual-Grid Approaches (GeneralBlock / EAA / Meshing):* Pioneering work by #cite(<Yu2009>, form: "prose")—later implemented in the C++ package _GeneralBlock_ #cite(<Xia2015>)—established a generalized procedure for identifying 3D rock blocks formed by finite disc-shaped fractures around complex excavations by decomposing subdomains into elementary blocks and re-assembling them after restoring finite fracture extents. Building on this lineage, #cite(<Zheng2019>, form: "prose") eliminated fictitious surfaces via planar Boolean operations to construct regulated B-rep outer boundaries together with interior fracture boundaries not directly involved in block closure, enabling direct use in contact detection and hydraulic modeling. In parallel, virtual-grid meshing methods—building on the mesh-gridding approach of #cite(<Zhang2012>, form: "prose") and implemented in _GeoSMA-3D_ by #cite(<Yang2022>, form: "prose")—introduce orthogonal virtual planes to bound finite fracture extents and identify tunnel keyblocks, trading exact geometric boundary representation for mesh-controlled discretization. Our optional top-down BSP&Merge oracle respectfully builds on the subdivide-and-merge paradigm established by #cite(<Yu2009>, form: "prose") and #cite(<Zheng2019>, form: "prose"), serving specifically as an independent cross-verification reference for the non-grid bottom-up BRep engine.

*Block Tracing Approach (BTA):* BTA methods directly construct an explicit B-Rep from intersection traces, face loops, and polyhedral shells #eg-cite(<Jafari2013>, <Tian2026>). #cite(<Jafari2013>, form: "prose") demonstrated that unsigned integer incidence matrices—counting edge and face uses (0 → 1 → 2) without orientation signs—combined with iterative regularization can extract 172,272 blocks efficiently on regular joint networks, concluding that explicit edge direction introduces unnecessary algorithmic complexity. While effective on clean, regularized inputs, our fault-injection and pinch-edge analyses (Sections~@sec:tracing and @sec:res_invariance) show that unsigned multiplicity counting cannot verify outward shell orientation versus inward cavities, cannot unambiguously partition multi-pair pinch edges where four or more half-edges meet, and provides no algebraic safeguard against subtle $10^(-16)$ rad floating-point defects that silently drop blocks while preserving total volume. Accordingly, directed half-edges represent *necessary complexity* rather than redundant bookkeeping when strict topological soundness is required.

== Critical Verification Gaps and Separation of Concerns <sec:gaps>

Synthesizing prior literature reveals four persistent gaps that limit engineering trustworthiness.

*Numerical Strategy — Exact Arithmetic vs. float64 Precision Boundaries and Solver Separation:* To eliminate floating-point rounding drift completely, #cite(<Zheng2016>, form: "prose") introduced an exact-arithmetic rock-block identification algorithm—an important theoretical milestone in round-off-free geometry. In practical engineering pipelines coupled with standard CAD kernels (OCCT) and double-precision discontinuum solvers, however, maintaining full exact arithmetic incurs substantial computational and interoperability overhead. Conversely, integrated finite-joint workflows also combine block identification with small-block treatment methods during conversion to improve discontinuum computational efficiency and reduce contact-stiffness sensitivity (as noted by #cite(<Tian2026>, form: "prose")). Although practical for block-based dynamic simulations, eager merging or heuristic uniform snapping alters the underlying geometry before validation—preventing auditability and erasing thin slabs or narrow rock bridges that may govern hydro-mechanical flow, keyblock geometry, or localized failure initiation. Our framework resolves both tensions through a *two-tier separation of concerns* under standard float64 arithmetic: Layer 1 enforces an explicit input-preservation policy (opt-in repair disabled by default; deterministic, logged normalization confined to the Degeneracy-Enabled profile) paired with explicit fail-safe abstention (UNCERTAIN / UNSUPPORTED) near machine-precision limits, while optional solver-specific simplifications (such as small-block merging or convex sub-meshing) are deferred cleanly to Layer 2 post-processing adapters.

*Internal Fractures, Rock Bridges, and Quantitative Area Auditing:* #cite(<Zheng2019>, form: "prose") established the valuable capability of constructing interior fracture boundaries alongside regulated outer block boundaries. Extending that contribution, ensuring engineering reliability for non-separating dead-end traces requires eliminating zero-thickness phantom faces (false contact stiffness) while quantitatively auditing fracture area conservation. Our framework pairs dangling-edge masking with post-approval embedded fracture patch re-embedding—verifying fracture-area balance within float64 tolerance and intact rock-bridge preservation across narrow gaps (Section~@sec:res_soundness)—alongside independent global non-overlap and coverage checks that scalar volume conservation ($Sigma V_i = V_Omega$) alone cannot enforce.

*Tunnel Excavation Stability, Lineage Provenance, and Open-Source Ecosystem:* While #cite(<Yu2009>, form: "prose"), #cite(<Xia2015>, form: "prose"), and #cite(<Yang2022>, form: "prose") advanced finite-joint block identification around underground excavations, and #cite(<Rasmussen2020>, form: "prose") made a notable contribution to open-source Python rock-mass generation with _UnBlocks_#super[_gen_], existing workflows typically encode excavations prior to verification or rely on convex sequential slicing exporting raw Visualization Toolkit (VTK) meshes without boundary-role tagging, parent–child lineage, or preserved non-separating internal cracks. By applying OCCT Boolean carving strictly _after_ 14-check verification passes, our framework preserves non-convex and higher-genus ($g >= 1$) blocks, explicit excavation free-face provenance, and SHA-256-verified solver-neutral bundles (Section~@sec:serialization).

*Verification-Backed Completeness and Reproducible Auditing:* Rather than relying on a single extraction path or closed-source heuristics, establishing trustworthiness requires combining (i) directed half-edge cancellation ($e_(i j)+e_(j i)=0$) over unsigned counting #cite(<Jafari2013>), (ii) dual-method equivalence reasoning (BRep primary vs. BSP&Merge optional oracle), (iii) adversarial fault injection catching compensating ($Delta V = 0$) errors, and (iv) an open, reproducible verification suite combining automated unit/regression tests and controlled system benchmarks (Sections~@sec:verification and @sec:results).

== Proposed Research Direction

To address these gaps, this paper introduces a verification-oriented framework anchored on three architectural principles: (1) *explicit input preservation* (opt-in repair disabled by default; deterministic, logged normalization scoped to the Degeneracy-Enabled profile) paired with independent 14-check auditing and explicit four-way fail-safe abstention (SUCCESS, FAIL, UNCERTAIN, UNSUPPORTED); (2) *decoupled role separation*, executing the bottom-up BRep engine standalone as the primary finite-extent path while employing a top-down BSP&Merge engine as an optional complementary cross-verification oracle; and (3) *two-tier geometry-to-solver separation*, delivering verified, solver-neutral binary partitions (Section~@sec:serialization) prior to any application-specific simplification.

#figure(
  image("images/fig2_topological_failure_modes_hybrid.svg", width: 100%),
  caption: [Canonical topological failure modes in 3D finite-joint rock block modeling: (a) floating-point micro-gaps creating open boundaries ($V - E + F != 2$); (b) dangling edges and zero-thickness phantom faces from non-persistent fractures terminating inside intact rock; (c) multi-plane intersection ambiguity yielding duplicate or overlapping polyhedra; and (d) toroidal genus shift ($g >= 1$) caused by through-excavations, illustrating the topological equivalence between an arched tunnel-pierced block and a torus ($V - E + F - H = 2(1 - g) = 0$).],
  placement: auto,
) <fig:2>


= Research Methodology <sec:method>

== Problem Formulation and Strict Input-Preservation Policy

We define valid rock blocks as the closed, connected, three-dimensional rock volumes remaining within a bounded domain $Omega subset RR^3$ after subtracting a set of finite planar polygonal fractures $cal(J) = {J_1, dots, J_m}$. Rather than mixing heuristic geometry modification with extraction, the framework strictly separates *input-preserving reconstruction* from *policy-guarded corrective operations*. Under the default *Core preservation policy*, opt-in repair snapping is disabled and general-position inputs are processed without heuristic coordinate shifts; any deterministic normalization required by higher profiles (e.g., origin centering, coplanar consolidation, or multi-surface vertex consolidation in the *Degeneracy-Enabled* profile) is explicitly enabled, logged, and bounded, while geometric uncertainty near float64 precision limits is surfaced transparently as UNCERTAIN or UNSUPPORTED.

== Base Geometric Processing and Four-Tier B-Rep Hierarchy

Each finite planar polygonal fracture $J_j$ and domain boundary face of $partial Omega$ is projected onto an orthonormal local 2D frame $(u, v)$ to compute analytical segment intersections and 2D clipped patches while minimizing 3D floating-point drift (Fig.~@fig:3(a)). All cutting surfaces are treated uniformly within a four-tier B-Rep topological hierarchy (Fig.~@fig:3(b)): vertices ($V$) storing global 3D and local 2D coordinates, directed half-edges ($E$) paired in opposite orientations $(e_(i j), e_(j i))$, closed counter-clockwise (CCW) planar faces ($F$), and oriented polyhedral shells assembling multi-shell blocks ($B$).

#figure(
  image("images/fig3_brep_topological_hierarchy_v2.svg", width: 100%),
  caption: [Four-tier B-Rep topological hierarchy and local 2D plane projection: (a) projecting finite planar polygonal fractures onto local orthonormal frames $(u, v)$ to minimize 3D floating-point drift; (b) vertices ($V$), opposite directed half-edges ($E$), closed CCW faces ($F$), and multi-shell blocks ($B$).],
  placement: auto,
) <fig:3>

== Deterministic Tracing and Directed Half-Edge Cancellation <sec:tracing>

In the primary bottom-up BRep engine, planar face loops are extracted on each local fracture plane by sorting outgoing directed segments in CCW order around each shared vertex and selecting the first segment turning clockwise (minimum CW angle $theta_"min"$) from the reversed incoming segment—equivalently, the sharpest left turn keeping the interior face on the left—ensuring deterministic, non-overlapping CCW face traversal. Adjacent 2D faces are then stitched into closed 3D polyhedral shells around each directed edge by choosing the minimum spatial right-turn dihedral angle ($phi_"min"$) measured from the incoming face plane. When non-persistent fractures terminate inside rock blocks and create pinch edges hosting two or more incident face pairs, the engine strictly enforces *pinch separation before interior slit removal*: pairs are matched 1:1 by minimum dihedral angle while excluding same-face front/back pairings and filtering $0 degree "/" 2 pi$ fold-backs within the angular tolerance $epsilon_"ang"$ (preventing float64 noise of $approx +10^(-16)$ rad from deleting valid separating faces).

To audit local closure and orientation consistency simultaneously, every directed boundary half-edge is accumulated into an edge-cancellation bucket enforcing exact opposite-direction parity ($e_(i j)(+1) + e_(j i)(-1) = 0$; Fig.~@fig:4). Unlike unsigned integer counting (0 → 1 → 2; #bare-cite(<Jafari2013>)), directed cancellation verifies both multiplicity and relative orientation in $O(1)$ per edge, immediately exposing flipped shells, open boundaries, or unbalanced pinch edges as non-empty residuals.

#figure(
  image("images/fig4_deterministic_tracing_edge_cancellation_v3.svg", width: 100%),
  caption: [Deterministic topological tracing and half-edge cancellation: (a) local 2D face-loop extraction via minimum CW angle from the reversed incoming segment ($theta_"min"$, sharpest left turn yielding a CCW loop) and 3D right-turn dihedral shell stitching ($phi_"min"$, with pinch-edge 1:1 pairing); (b) $O(1)$ half-edge cancellation bucket confirming balanced opposite-edge multiplicity (zero residual unmatched half-edges) for watertight closure.],
  placement: auto,
) <fig:4>

== Input Preservation, Regularization, and Profile-Controlled Capabilities

To avoid distorting physical rock bridges and keep every geometric assumption explicit, four mechanisms govern topological handling (Fig.~@fig:5).

*Policy-Guarded Bounded Repair:* Beyond the deterministic profile normalization above, bounded geometric repair is excluded from the default preservation mode and permitted only under an explicit displacement bound $epsilon_"snap"$ (at most two bounded iterations, followed by mandatory full re-verification). Any proposal exceeding tolerance or closing an intact rock bridge is automatically rejected.

*Dangling-Edge Regularization and Embedded Fracture Preservation:* Dead-end edges and incomplete traces that cannot close a 3D loop are iteratively masked from block separation to eliminate zero-thickness phantom faces. The original non-separating fracture geometry is then restored post-approval as an embedded fracture patch attribute, conserving fracture surface area without falsely splitting intact rock.

*Profile-Controlled Capabilities:* The strict *Core* profile supports general-position, single-shell blocks and explicitly refuses (UNSUPPORTED) multi-surface degeneracies and nested cavities. Coplanar overlay and multi-surface vertex/edge consolidation are activated only under the *Degeneracy-Enabled* profile, while nested void containment (outward outer shell paired with inward cavity shell) is activated under the *Multi-Shell* profile.

*Topology-Aware Acceptance (Through-Tunnels and Cavities):* Rather than requiring the simple-polyhedron formula ($V - E + F = 2$) or artificially splitting ring- and tunnel-pierced blocks with fictitious planes, each closed boundary shell $r$ is evaluated under the generalized Euler–Poincaré relation, $V_r - E_r + F_r - H_r = 2(1 - g_r)$, where $V_r$, $E_r$, and $F_r$ are the counts of vertices, edges, and faces, $H_r$ is the number of inner hole loops on faces (e.g., tunnel portals), and $g_r >= 0$ is the genus (number of through-tunnels or handles). Consequently, hollow blocks with internal cavities (multiple closed shells, each with $g_r = 0$) and blocks pierced by through-tunnels ($g_r >= 1$) are accepted directly without distortion; convex sub-meshing and small-block merging are deferred to optional downstream solver adapters (Layer 2). Every evaluation terminates deterministically in one of four mutually exclusive outcomes: SUCCESS, FAIL, UNCERTAIN, or UNSUPPORTED.

#figure(
  image("images/fig5_self_healing_engine_workflow_v2.svg", width: 100%),
  caption: [Explicit input-preservation policy (bounded repair excluded from the default preservation mode) and policy-guarded bounded repair / regularization workflows: (a) bounded micro-gap shared-vertex recomputation, (b) dangling-edge masking preserving intact rock bridges via embedded fracture patches, and (c) degeneracy-profile coplanar-boundary alignment. Destructive bridge-closing or sliver-collapsing edits are rejected.],
  placement: auto,
) <fig:5>

== Excavation Carving and Solver-Neutral Serialization <sec:serialization>

Unlike workflows that either encode excavation surfaces as initial cutting planes prior to block verification or export unverified VTK meshes after convex slicing, our pipeline applies native OpenCASCADE (OCCT) Boolean carving strictly _after_ the finite-joint partition passes all 14 verification gates. Complex concave excavations (e.g., arched or horseshoe tunnels) are subtracted from verified block systems while preserving topological integrity. Each resulting boundary face is tagged explicitly by provenance—matching whether it lies on the original domain boundary (ORIGINAL\_EXTERIOR), an input fracture surface (JOINT\_INTERFACE), or the newly carved excavation surface (EXCAVATION\_FREE\_FACE)—while non-separating internal cracks remain attached as embedded fracture patch records and parent–child relationships are tracked as unchanged, modified, split, or removed lineage entries (Fig.~@fig:7(a)).

Verified outputs are exported using the solver-neutral `rockblocks-json-npz` (schema version p4.v1) format (Fig.~@fig:7(b)), comprising `manifest.json` (schema version and SHA-256 digests), `model.json` (topology, face interfaces, and boundary roles), `geometry.npz` (binary float64 coordinates and int64 index arrays loaded without code execution), and optional `embedding.json` and `lineage.json` files. The bundle reader enforces schema and digest integrity on import, and the accompanying solver-adapter interface defines an abstract protocol only (concrete adapters for specific DEM, DDA, or block-based solvers are not included in this study and are intentionally left to downstream Layer 2 integration). Rather than relying on solver-side spatial sorting and tolerance-sensitive face-pair re-intersection at $t = 0$, the verified bundle provides exact face-to-face contact adjacency between adjacent block pairs and boundary-role tags for direct $O(1)$-indexed initialization.

== Verification Suite and Multi-Tier Acceptance Protocol <sec:verification>

Candidate block assemblies are promoted to a verified block assembly only after passing the independent 14-check verification protocol (Fig.~@fig:6), organized across four pillars: (1) *Input & Geometry Integrity* (3 checks: source schema/bounds, V–E–F incidence, self-intersections), (2) *Topology & Closure Audit* (3 checks: edge reversals, pinch-aware shell closure, manifold vertex neighborhoods), (3) *Individual Block Validity* (3 checks: positive signed volume, connectedness, outward/inward shell orientation), and (4) *Global Partition Integrity* (5 checks: duplicate blocks, interior overlaps, 1:1 coverage bijection, volume balance, and interface consistency). Any opt-in bounded repair must pass full re-verification prior to promotion.

#let tab_outcome_gate = table(
  columns: (0.80fr, 1.25fr, 2.55fr),
  inset: 3.4pt,
  align: (left, left, left),
  stroke: (x, y) => 0.4pt + luma(160),
  [*Outcome*], [*Implemented trigger*], [*Current publication-profile rule*],
  [SUCCESS], [All required checks pass], [The candidate satisfies the requested 14-check verification profile; post-approval workflows may proceed.],
  [FAIL], [A definite invalidity is detected], [A required check reports finite, non-conforming geometry or topology, such as overlap, an open shell, or invalid volume.],
  [UNCERTAIN], [An indeterminate numerical predicate], [Values inside the configured uncertainty band are not forced to pass or fail: e.g., positional measures in $(epsilon, 10 epsilon]$, or plane/trace angles near $epsilon_theta$. The paper configuration uses $epsilon = 10^(-9)$ m and $epsilon_theta = 10^(-9)$ rad; coordinate magnitudes above $10^4$ m before admissible origin centering also remain indeterminate.],
  [UNSUPPORTED], [Requested capability is outside the active profile], [The backend cannot support a requested capability, or a profile-specific condition is rejected explicitly rather than repaired silently.],
)

#figure(
  tab_outcome_gate,
  kind: table,
  caption: [Four-way outcome rule used by the verification gate. The positional and angular uncertainty bands, coordinate range guard, and capability/profile branch are reported as implemented rather than calibrated in this study. Degenerate-area and degenerate-volume tolerances in the publication profile are both $10^(-12)$, while the disabled opt-in repair path has a maximum snap limit of $10^(-6)$ m.],
  placement: auto,
) <tab:outcome_gate>

The benchmark suite spans five targeted verification families (individual case IDs and parameters are detailed in Tables~@tab:sec41_matrix–@tab:sec42_invariance): (i) canonical analytical partitions and ultra-thin slabs; (ii) multi-plane degeneracy and micro-gap stress tests; (iii) enclosed cavities, intact 3D rock bridges, and fracture-area conservation; (iv) order, representation, scale, rotation, and large-coordinate invariance; and (v) concave OCCT excavation carving, lineage tracking, and p4.v1 round-trip integrity. For traceability against the open verification suite, test identifiers follow compact prefixes: SV-\* denotes system-verification cases grouped by category (T: analytical reference, D: degeneracy, C: coplanar/gap contact, G: bounded-repair guards, M: multi-shell/open fracture, E: embedded area conservation, I: order/representation invariance, R: rigid-transform/coordinate robustness), UT-VER-\* denotes unit-level verifier fault-injection tests, and REG-\* denotes regression tests. Specifically, the seven unit-cube ($[0, 1]^3$) analytical reference models are T00 (intact cube, 1 block), T01 (single internal finite fracture, 1 block), T02 (single persistent vertical cut, 2 blocks), T03 (two intersecting internal finite fractures, 1 block), T04 (three orthogonal persistent cuts, 8 blocks), T05 (vertical plus oblique persistent cuts, 4 blocks), and T06 (two parallel vertical cuts spaced by 1 μm, 3 blocks).

#figure(
  image("images/fig6_4pillar_verification_protocol_v3.svg", width: 100%),
  caption: [Four-pillar verification protocol separating candidate block generation, independent 14-check watertightness/coverage/non-overlap gates (with illustrative schematics for each pillar), adversarial fault-injection auditing, and deterministic four-way approval control (SUCCESS, FAIL, UNCERTAIN, UNSUPPORTED).],
  placement: auto,
) <fig:6>

#figure(
  image("images/fig7_solver_serialization_contact_search_v2.svg", width: 100%),
  caption: [Excavation boundary-role tagging, parent–child lineage tracking, and solver-neutral `rockblocks-json-npz` (bundle schema version p4.v1) serialization layout comprising `manifest.json` (SHA-256 digests), `model.json`, zero-pickle `geometry.npz`, and optional `embedding.json` / `lineage.json` files for direct discontinuum solver initialization.],
  placement: auto,
) <fig:7>

== Dual-Method Equivalence and End-to-End Engineering Integrity <sec:equivalence>

To establish why BRep (primary finite-extent engine) and BSP&Merge (optional complementary oracle) should agree—and how that agreement translates into practical engineering trust—we formalize the target partition and both algorithmic paths concisely as a *conditional equivalence proposition* under exact arithmetic, bounded convex/planar domains, and general-position (or fully normalized) fracture inputs.

Given a bounded rock domain $Omega subset RR^3$ and finite planar polygonal fractures $cal(J) = {J_1, dots, J_m}$ with union $cal(F) = union.big_(j=1)^m J_j$, define the ground-truth block partition from the connected components ${C_1, dots, C_K}$ of $Omega backslash cal(F)$ as
$ cal(P)^*(Omega, cal(J)) = { B_i^* = overline("int"(C_i)) mid(|) i = 1, dots, K }. $
Taking the closure of each interior retains genuine 3D rock volumes while preserving non-separating internal fractures (rock bridges) without generating zero-thickness phantom faces.

*Bottom-Up BRep Convergence (Primary):* Constructing $V -> E -> F(theta_"min") -> S(phi_"min")$ boundaries directly from finite fractures and enforcing one-to-one opposite half-edge cancellation,
$ sum_(f in S) partial f = 0 quad (e_(i j) + e_(j i) = 0), $
ensures closed, consistently oriented shells. Combined with the four-pillar validity conditions (positive signed volume $V_i > 0$, non-intersecting closed shells, disjoint interiors $"int"(B_i) inter "int"(B_k) = diameter$, and full-domain balance $sum V_i = V_Omega$) and no artificial cuts, the resulting partition satisfies $cal(P)^("BRep") = cal(P)^*$.

*Top-Down BSP&Merge Convergence (Optional Oracle):* Binary space partitioning (BSP) recursively bisects the bounded domain $Omega$ by each fracture's supporting infinite plane $H_j in cal(H) = {H_1, dots, H_m}$ ($J_j subset.eq H_j$), splitting every intersected convex cell into positive and negative half-space children. Because each cell remains strictly convex and pairwise disjoint, the leaf cells $cal(C) = {c_1, dots, c_M}$ form a strict refinement $cal(C) prec.eq cal(P)^*$ with no fracture crossing any cell interior. Merging adjacent cells across any shared 2D face $f_(a b) = c_a inter c_b$ that is *not fully covered* by coplanar finite fractures,
$ c_a ~ c_b <==> "area"(f_(a b)) > 0 quad and quad "area"(f_(a b) backslash cal(F)) > 0, $
and forming equivalence classes under the transitive closure $scripts(tilde)^*$ eliminates all virtual cuts while preserving fully covered real fracture boundaries and intact rock bridges (including partially penetrated interfaces), giving $cal(P)^("BSP") = { union.big_(c in [c]) c mid(|) [c] in cal(C) \/ scripts(tilde)^* } = cal(P)^*$.

*Dual-Method Equivalence and Practical Role Separation:* Under exact geometry and exact arithmetic, both opposite algorithmic paths converge to the same invariant target:
$ cal(P)^("BRep") = cal(P)^* = cal(P)^("BSP") ==> cal(P)^("BRep") = cal(P)^("BSP"). $
Because their reconstruction failure modes are complementary (BRep: missing traces, open or duplicate shells; BSP&Merge: unmerged virtual faces or erroneous merges across real fractures), achieving a 1:1 bijection (block count, volume, centroid, axis-aligned bounding box [AABB], and boundary-role areas) provides strong evidence against accidental agreement on an invalid partition. In practice, BRep runs standalone behind the 14-check gate, while BSP&Merge serves as an optional verification oracle on benchmarks and high-risk models where its combinatorial intermediate-cell count remains tractable.

Connecting this conditional equivalence proposition to four operational guarantees establishes end-to-end engineering integrity across theory and implementation: (i) *fail-safe abstention* (UNCERTAIN/UNSUPPORTED) near float64 limits; (ii) *order and coordinate invariance* across permutations, rotations, and origin shifts; (iii) *self-diagnostic fault detection* via adversarial fault injection including $Delta V = 0$ compensating errors; and (iv) *transparent auditing of shared components* (input parsing, volume integration, and the verification engine itself) anchored separately against analytical benchmarks (T00–T06, defined in Section~@sec:verification, and exact four-plane concurrence).


= Results <sec:results>

== Boundary Consistency and Block Validity (Soundness and Closure) <sec:res_soundness>

To evaluate whether the proposed framework consistently constructs closed, watertight, non-overlapping, and domain-complete 3D rock blocks from finite planar polygonal fracture networks (RQ1 and RQ3), we organize the Section~@sec:res_soundness experiments across four explicitly defined capability profiles: the *Core (general-position)* profile (non-parallel intersections, single-shell blocks, opt-in repair disabled), the *Degeneracy-Enabled* profile (coplanar overlay and multi-surface vertex/edge consolidation), the *Multi-Shell* profile (cavity containment for nested blocks), and the *Post-Approval Re-Embedding* stage (area-conserving fracture restoration on verified blocks). Every approved partition is checked both by the independent 14-check verification protocol and by an independent geometry verifier that reconstructs polyhedra from vertex coordinates to enforce a one-to-one spatial bijection against analytical regions. Table @tab:sec41_matrix defines each benchmark case, its active profile, its verified quantitative outcome, and its corresponding repository suite identifier for reproducibility. All 59 automated verification and fault-injection tests in this suite passed (0 failed, 0 skipped) under the native C++20 float64 geometry engine.

#let tab_sec41 = table(
  columns: (1.55fr, 1.05fr, 2.35fr, 0.95fr),
  inset: 4.5pt,
  align: (left, left, left, left),
  stroke: 0.5pt + luma(160),
  table.header([*Benchmark Case*], [*Profile*], [*Key Verified Outcome*], [*Suite ID*]),
  [Canonical & non-orthogonal cuts],
  [Core],
  [All blocks match analytical regions 1:1; non-orthogonal case yields 4 blocks ($0.045, 0.225, 0.275, 0.455$ m#super[3]), 4-block cyclic adjacency, 14/14 PASS],
  [SV-T00–T05],

  [4-plane point & 3-plane line concurrence],
  [Core / Degeneracy],
  [Core safely rejects (UNSUPPORTED); Degeneracy yields 14 blocks (max err. $4.16 times 10^(-17)$ m#super[3]) and 6 columnar blocks (0 slivers)],
  [SV-D01, D02],

  [Fault-injection & compensating error],
  [Core (audit)],
  [Open, reversed, duplicate, missing, and compensating defects (exact $Sigma V = 1.000$ m#super[3]) are all blocked],
  [UT-VER-001–009],

  [Thin-slab thickness sweep ($10^(-1)$–$10^(-9)$ m)],
  [Core],
  [3 blocks exact down to $t = 10^(-8)$ m (rel. err. $5.02 times 10^(-9)$); $t lt.eq 3 times 10^(-9)$ m safely flagged UNCERTAIN],
  [SV-T06+],

  [Rock-bridge gap sweep ($10^(-1)$–$10^(-9)$ m, 0)],
  [Degeneracy],
  [Intact single block ($1.000$ m#super[3]) across all $g gt.eq 10^(-9)$ m; splits into 2 blocks only at true contact $g = 0$ m],
  [SV-C01–C04],

  [Acute-wedge angle sweep ($30 degree$–$(10^(-5)) degree$)],
  [Core],
  [4 blocks preserved down to $(3 times 10^(-5)) degree$ (rel. err. $2.04 times 10^(-10)$); $(10^(-5)) degree$ safely flagged UNCERTAIN],
  [Sec.~@sec:res_micro sweep],

  [Bounded-repair policy guards],
  [Degeneracy],
  [Zero snapping in preservation mode; proposals exceeding $epsilon_"snap"$ or closing rock bridges rejected],
  [SV-G01–G05],

  [Enclosed tetrahedron cavity & 101-pt scan],
  [Core / Multi-Shell],
  [Core rejects (UNSUPPORTED); Multi-Shell yields $47/48 + 1/48 = 1.000$ m#super[3], 0 overlap/gap along diagonal],
  [SV-M01, REG-001],

  [Open 3-face fracture & 4-joint balance],
  [Multi-Shell + Re-Emb.],
  [Preserves 1 intact block ($1.000$ m#super[3]) with $0.375 "/" 0.375$ m#super[2] embedded; 4-joint residual $0.00$ m#super[2]],
  [SV-M02, SV-E01–E04],
)

#figure(
  tab_sec41,
  kind: table,
  caption: [Nomenclature, capability profiles, quantitative outcomes, and repository suite IDs for Section~@sec:res_soundness verification (59/59 automated tests passed).],
  placement: auto,
) <tab:sec41_matrix>

=== Multi-Plane Concurrence Accuracy and Fault-Injection Audit

Multi-plane intersections (Fig.~@fig:2(c)) pose a fundamental numerical challenge in finite-precision geometry: even when four cutting planes coincide at one exact mathematical point $p^*$ with zero input error, solving the four distinct triple-plane combinations $binom(4, 3) = 4$ in float64 produces separated intersection estimates. Fig.~@fig:8(a) sweeps the z-rotation angle $phi in [0 degree, 90 degree]$ (tilted $20 degree$ about $x$) on this exact four-plane concurrence model (SV-D01). Across generic orientations, the maximum pairwise vertex spread fluctuates on the order of machine epsilon ($epsilon_"mach" = 2.22 times 10^(-16)$ m; e.g., $1.86 times 10^(-16)$ m at $phi = 30 degree$, shown in the inset). Under the Core profile without multi-surface consolidation, both the rotated four-plane model and the three-plane collinear axis model (SV-D02) terminate safely with UNSUPPORTED (UNSUPPORTED\_MULTI\_SURFACE\_EVENT). Enabling multi-surface consolidation merges all four planes into a single interior vertex ($gt.eq 4$ incident planes) and reproduces the exact 14-block volume profile ($6 times 1/48$, $6 times 5/48$, and $2 times 1/8$ m#super[3]\; $Sigma V = 1.000$ m#super[3]) with maximum relative error $6.66 times 10^(-16)$ ($lt.eq 3 epsilon_"mach"$) and maximum absolute error $4.16 times 10^(-17)$ m#super[3] across all 14 blocks (Fig.~@fig:8(b)).

Fig.~@fig:8(c)–(d) quantifies why scalar volume conservation cannot substitute for independent spatial auditing. In Fig.~@fig:8(c), a parametric compensating-error sweep places two blocks $[0, 0.5 + delta]$ and $[0.5 - delta, 1 - 2 delta]$ inside $[0, 1]^3$ ($delta in [0.02, 0.16]$ m; $delta = 0.10$ m reproduces canonical UT-VER-006). For every $delta > 0$, total volume equals $1.000$ m#super[3] identically ($|Sigma V - 1| = 0$, causing the volume-balance check to return PASS), yet the hidden interior overlap and missing void both equal $2 delta$ m#super[3] and are caught (FAIL) by the overlap and coverage checks at every tested $delta$. Fig.~@fig:8(d) reports the live 6$times$5 fault-injection audit matrix across valid, open-shell, reversed-face, duplicate-block, missing-half, and compensating-error models, confirming that no defective geometry passes all required gates.

#figure(
  image("images/fig8_multi_intersection_and_compensating_error.svg", width: 100%),
  caption: [Multi-plane concurrence accuracy and fault-injection verification (Table @tab:sec41_matrix): (a) measured float64 maximum vertex spread among the four $C(4,3)$ triple-plane intersections of exact four-plane concurrence across rotation angle $phi in [0 degree, 90 degree]$ (inset: split vertices at $phi = 30 degree$, spread $1.86 times 10^(-16)$ m); (b) extracted 14-block volume profile $V_i$ overlaid on the analytical exact solution $V_i^*$ ($6 times 1/48$, $6 times 5/48$, and $2 times 1/8$ m#super[3]\; max relative error $6.66 times 10^(-16) lt.eq 3 epsilon_"mach"$\; inset: exploded 3D partition); (c) parametric compensating-error sweep where $|Sigma V - 1| = 0$ passes volume checking while overlap and missing void ($2 delta$) are caught across all $delta > 0$; (d) live 6$times$5 fault-injection audit matrix highlighting the compensating-error row (Vol. = PASS, Overlap/Cover. = FAIL).],
  placement: auto,
) <fig:8>

=== Length, Gap, and Dihedral-Angle Resolution Limits <sec:res_micro>

Tolerance-based reconstruction faces an intrinsic trade-off when a single uniform snapping threshold is used (Fig.~@fig:2(a)): any fixed threshold $epsilon$ either collapses valid thin blocks ($t < epsilon$) or seals intact rock bridges ($g < epsilon$). To characterize the proposed input-preserving pipeline without arbitrary single-point tuning, Fig.~@fig:9 performs three live multi-decade parameter sweeps. Across 17 thin-slab thicknesses spanning $t in [10^(-9), 10^(-1)]$ m (Fig.~@fig:9(a)–(b)), the framework extracts all 3 blocks accurately down to $t = 10^(-8)$ m, with relative volume error $|V_"min" - t| \/ t$ scaling cleanly along the expected float64 slope $-1$ ($O(epsilon_"mach") \/ t$): from $2.78 times 10^(-16)$ at $t = 10^(-1)$ m to $2.88 times 10^(-11)$ at $t = 10^(-6)$ m and $5.02 times 10^(-9)$ at $t = 10^(-8)$ m. At $t lt.eq 3 times 10^(-9)$ m, rather than collapsing the slab into 2 blocks, the predicate guard transitions safely to UNCERTAIN.

In the companion coplanar rock-bridge sweep (Fig.~@fig:9(c)), the intact single-block volume ($1.000$ m#super[3]) is preserved across all positive gaps from $g = 10^(-1)$ m down to $g = 10^(-9)$ m—avoiding the premature over-fragmentation exhibited by a uniform 5 μm snap baseline—and splits into 2 blocks only at exact geometric contact $g = 0$ m. Finally, Fig.~@fig:9(d) evaluates angular resolution via an acute-wedge dihedral-angle sweep from $theta = 30 degree$ down to $(10^(-5)) degree$. Relative volume error again follows the $O(epsilon_"mach") \/ theta$ scaling law—exact ($0.0$) at $30 degree$ and $10 degree$, $4.10 times 10^(-13)$ at $0.01 degree$, and $2.04 times 10^(-10)$ at $(3 times 10^(-5)) degree$ ($0.108''$)—before safely triggering the UNCERTAIN guard at $(10^(-5)) degree$. Consistent with these geometric limits, bounded-repair policy tests (SV-G01–G05) confirm that zero snapping occurs in preservation mode, vertex-recomputation proposals exceeding the snap limit are rejected, and destructive bridge-closing proposals are blocked even at $0.1 epsilon_"snap"$. Practical engineering implications of preserving sub-micrometer slivers under the two-tier Layer 1/Layer 2 architecture are discussed in Section~@sec:disc_layer.

#figure(
  image("images/fig9_micro_resolution_contrast.svg", width: 100%),
  caption: [Multi-decade geometric and numerical resolution sweeps (49 live engine evaluations; Table @tab:sec41_matrix): (a) thin-slab minimum block volume $V_"min"$ versus thickness $t in [10^(-9), 10^(-1)]$ m; (b) relative volume error $|V_"min" - t| \/ t$ following $O(epsilon_"mach") \/ t$ down to $t = 10^(-8)$ m before transitioning to the UNCERTAIN guard at $t lt.eq 3 times 10^(-9)$ m; (c) coplanar rock-bridge gap sweep preserving 1 intact block for all $g gt.eq 10^(-9)$ m and splitting only at exact contact $g = 0$ m (contrasted with a uniform 5 μm snapping reference); (d) acute-wedge dihedral-angle error following $O(epsilon_"mach") \/ theta$ down to $(3 times 10^(-5)) degree$ with safe UNCERTAIN transition at $(10^(-5)) degree$.],
  placement: auto,
) <fig:9>

=== Multi-Shell Cavities, Open 3D Rock Bridges, and Fracture Area Conservation <sec:res_cavity>

Fig.~@fig:10 evaluates nested containment and non-separating finite-fracture preservation (Fig.~@fig:2(b)). In the enclosed-tetrahedron cavity benchmark (SV-M01), four finite triangular fractures bound a tetrahedron ($1/48$ m#super[3]) completely inside $[0, 1]^3$. A single-shell assumption omits the inner cavity boundary and double-counts the cavity volume ($1.000 + 1/48 = 1.0208$ m#super[3], $+2.08\%$ overlap); accordingly, the Core profile rejects this input safely (UNSUPPORTED\_MULTIPLE\_SHELLS). Under the Multi-Shell profile (Fig.~@fig:10(a)), the host block subtracts the cavity shell ($47/48$ m#super[3]) to match exact total volume $1.000000$ m#super[3]. A live 101-point point-in-block scan ($Delta s = 0.01$ m) along the cube diagonal $(s, s, s)$ for $s in [0, 1]$ m (Fig.~@fig:10(b)) confirms strictly mutually exclusive classification across the analytical cavity interval $s in [0.25, 5/12]$ m (0 doubly occupied points, 0 unassigned points).

Removing one triangular face yields an open 3-face fracture network (SV-M02) with $0.375$ m#super[2] total area (Fig.~@fig:10(c)). Extending its three supporting planes infinitely—as in persistent-plane slicing—artificially over-fragments the intact rock mass into 8 blocks (volumes ranging from $1/64$ to $27/64$ m#super[3]), whereas prune-and-forget cleanup retains 1 block while erasing 100% of the internal fracture area. In contrast, combining Multi-Shell reconstruction with Post-Approval Re-Embedding preserves the single intact block ($1.000$ m#super[3]) and retains 100% of the internal triangle area ($0.375 "/" 0.375$ m#super[2], residual $0.00$ m#super[2]). Across the four-joint mixed-boundary area-balance test (SV-E04: shared, mixed, exposed, and exterior joints), Fig.~@fig:10(d) confirms area conservation within float64 tolerance: source area $4.50$ m#super[2] equals unique embedded area $2.50$ m#super[2] plus exterior excluded area $2.00$ m#super[2] (reported residual $0.00$ m#super[2]).

#figure(
  image("images/fig10_cavity_bridge_embedding_contrast.svg", width: 100%),
  caption: [Multi-shell cavity containment, open 3D fracture partitioning, and area conservation (Table @tab:sec41_matrix): (a) Multi-Shell 3D cutaway of the enclosed tetrahedron cavity host ($47/48$ m#super[3]) and inner tetrahedron ($1/48$ m#super[3]) showing the diagonal scan line $(s, s, s)$ with entry/exit markers at $s = 0.25$ and $0.42$ m; (b) dual-track live 101-point point-in-block scan ($Delta s = 0.01$ m) separating host and inner membership across $[0.25, 5/12]$ m (0 overlaps, 0 gaps); (c) equal-volume ($1.000$ m#super[3]) stacked comparison for the open 3-face fracture showing persistent-plane extension (1 column sliced into 8 artificial blocks) versus the proposed finite-joint partition (1 intact block retaining $0.375 "/" 0.375$ m#super[2] embedded area; inset: open 3-face geometry); (d) two-column stacked fracture area conservation for the four-joint mixed-boundary test ($2.50$ m#super[2] embedded vs. $2.00$ m#super[2] exterior excluded; source $4.50$ m#super[2], residual $0.00$ m#super[2]).],
  placement: auto,
) <fig:10>

== Order, Representation, and Transformation Invariance and Dual-Method Cross-Verification <sec:res_invariance>

A deterministic block-extraction pipeline must produce identical spatial partitions regardless of input ordering, surface orientation encoding, or rigid coordinate representation, and must verify completeness independently of any single tracing algorithm. Table @tab:sec42_invariance summarizes 49 invariance experiments together with the seven-case dual-method benchmark (T00–T06, corresponding to SV-T00–T06), visualized in Fig.~@fig:11.

#let tab_sec42 = table(
  columns: (2.3fr, 0.8fr, 2.7fr, 1.3fr),
  inset: 4.5pt,
  align: (left, center, left, left),
  stroke: (x, y) => 0.4pt + luma(160),
  [*Verification Family*], [*Trials*], [*Key Quantitative Outcome*], [*Suite ID*],
  [Joint input permutations (T04, T05)], [8], [100% adjacency match; max $|Delta V| = 0.0$ m#super[3]], [SV-I01],
  [Polygon loop start shifts (T04, T05)], [6], [100% adjacency match; max $|Delta V| = 0.0$ m#super[3]], [SV-I02],
  [Full & partial normal reversals], [6], [100% outward shells; max $|Delta V| = 0.0$ m#super[3]], [SV-I03],
  [Source-ID renaming (T02, T05)], [2], [100% provenance preserved; max $|Delta V| = 0.0$ m#super[3]], [SV-I04],
  [Length-scale sweep ($10^(-3)$–$10^(3)$ m)],
  [7],
  [8 blocks exact; max rel. err. $1.11 times 10^(-16) < epsilon_"mach"$],
  [SV-R04],

  [3D rotation sweep ($0 degree$–$330 degree$)],
  [12],
  [4 blocks preserved; rel. err. $2.44 times 10^(-16)$–$2.00 times 10^(-15)$],
  [SV-R03],

  [Origin shift ($10^(0)$–$10^(7)$ m)],
  [8],
  [Raw UNCERTAIN at $gt.eq 10^(4)$ m; centered valid to $10^(6)$ m],
  [SV-R01, R02],

  [Dual-method parity (T00–T06)],
  [7],
  [7/7 exact block counts; max $|Delta V| = 3.33 times 10^(-16)$ m#super[3]],
  [BRep / BSP&Merge],
)

#figure(
  tab_sec42,
  kind: table,
  caption: [Summary of invariance sweeps and canonical dual-method cross-verification (BSP&Merge: optional top-down supporting-plane BSP + finite-extent merge oracle; BRep: primary bottom-up finite-joint boundary-representation reconstruction engine).],
  placement: auto,
) <tab:sec42_invariance>

Across all 22 input-order and representation trials—covering joint permutations, polygon start-vertex shifts, full and partial normal reversals, and source-identifier renaming—both block counts and block-to-block adjacency graphs match 100% with bitwise-identical block volumes (max $|Delta V| = 0.0$ m#super[3], Table @tab:sec42_invariance). Scaling the three-cut domain T04 across six orders of magnitude ($L in [10^(-3), 10^(3)]$ m, Fig.~@fig:11(a)) maintains relative dimensionless volume error strictly below machine epsilon ($0.0$ for $L lt.eq 0.1$ m and $1.11 times 10^(-16)$ for $L gt.eq 1$ m), while rotating the non-orthogonal benchmark T05 through twelve 3D orientations ($phi in [0 degree, 330 degree]$, tilted $20 degree$ about $x$, Fig.~@fig:11(b)) keeps relative error within $2.4$–$20.0 times 10^(-16)$ ($1.1$–$9.0 times epsilon_"mach"$).

Fig.~@fig:11(c) characterizes coordinate cancellation under large rigid translations $Delta in [10^(0), 10^(7)]$ m (representative of Universal Transverse Mercator, UTM, mine-survey coordinates). Without centering, the solver accepts offsets up to $10^(3)$ m and safely flags UNCERTAIN\_COORDINATE\_RANGE at $Delta gt.eq 10^(4)$ m. Enabling work-origin centering unlocks a $+1,000 times$ translation range through $Delta = 10^(6)$ m, where relative volume error grows linearly as $O(Delta dot epsilon_"mach")$ yet remains $1.51 times 10^(-10)$ at $10^(6)$ m—roughly $70 times$ below the verification tolerance ($epsilon_"vol" = 10^(-8)$). At $Delta = 10^(7)$ m (exceeding Earth's radius), input coplanarity quantization exceeds tolerance and the system terminates safely with UNSUPPORTED rather than producing corrupted blocks.

Finally, Fig.~@fig:11(d) establishes cross-verification parity across all seven canonical benchmarks (T00–T06, including the 1 μm thin-slab case T06) between the primary BRep engine and the optional BSP&Merge oracle, confirming the dual-method equivalence established in Section~@sec:equivalence. All seven cases match exactly (1, 1, 2, 1, 8, 4, 3 blocks) with maximum volume discrepancy $3.33 times 10^(-16)$ m#super[3].

#figure(
  image("images/fig11_invariance_and_dual_method.svg", width: 100%),
  caption: [Order, representation, and transformation invariance and dual-method parity (Table @tab:sec42_invariance): (a) six-decade length-scale sweep ($L in [10^(-3), 10^(3)]$ m, linear error scale showing exact 0.0 for $L lt.eq 0.1$ m and $1.11 times 10^(-16) < epsilon_"mach"$ above; 22 order/representation invariance trials summarized in Table @tab:sec42_invariance); (b) standalone full-circle 3D rotation sweep ($phi in [0 degree, 330 degree]$, tilted $20 degree$ about $x$) on the same $10^(-16)$ scale ($2.4$–$20.0 times 10^(-16)$, i.e., $1.1$–$9.0 times epsilon_"mach"$); (c) large-coordinate origin-shift recovery contrasting the uncentered baseline (UNCERTAIN at $Delta gt.eq 10^(4)$ m) against work-origin centering (unlocking $+1,000 times$ range through $10^(6)$ m, still $approx 70 times$ below $epsilon_"vol" = 10^(-8)$, and safely UNSUPPORTED at $10^(7)$ m due to input quantization); (d) log-log 1:1 volume parity across all 20 blocks of canonical benchmarks T00–T06 including the 1 μm thin slab T06 (7/7 exact block counts, max $|Delta V| = 3.33 times 10^(-16)$ m#super[3]).],
  placement: auto,
) <fig:11>

== Real-Scale Finite-DFN Reconstruction, Excavation Interaction, and Solver Serialization

Rock-bridge preservation and internal-fracture retention at the micro-scale were quantified in Sections~@sec:res_micro–@sec:res_cavity (Fig.~@fig:9–Fig.~@fig:10), confirming zero false bridge closure down to $g = 10^(-9)$ m and 100% embedded area retention (0.375 / 0.375 m#super[2]) for non-separating open 3D fractures. To test scalability, real-world degeneracy resilience, and downstream engineering utility, the pipeline is evaluated on the real-scale field-derived tunnel benchmark (hereafter *Tunnel-26*; archived dataset `tundemo_204`): a $20 times 20 times 20$ m (8,000.0 m#super[3]) rock mass intersected by 26 finite-extent planar polygonal fractures and excavated by a 38-sided concave arched tunnel ($1,460.8$ m#super[3] excavated volume) using the native OpenCASCADE (OCCT) Boolean engine (Fig.~@fig:12(a)). The approved 557-block assembly includes 67 non-convex blocks—both tunnel-carved blocks and pure finite-joint concave blocks such as Block \#343 ($2.43$ m#super[3], zero excavation faces, $270 degree$ re-entrant dihedral edge, $V \/ V_"hull" = 0.77$), confirming geometry that requires non-convex representation without virtual extensions.

Independent execution of BSP&Merge (oracle) and BRep (primary) yields identical pre-excavation (567 vs. 567 blocks) and post-excavation (557 vs. 557 blocks) partitions passing all 14 verification gates. Across all 557 blocks spanning ten orders of magnitude in volume—from $4.22 times 10^(-8)$ m#super[3] slivers to $325.65$ m#super[3] intact blocks—Fig.~@fig:12(b) confirms 1:1 volume parity along $V_"BRep" = V_"BSP"$ (median relative difference $4.09 times 10^(-15)$, 95th percentile $6.37 times 10^(-14)$, maximum $1.52 times 10^(-12)$, total-volume difference $7.28 times 10^(-12)$ m#super[3]). Surface areas agree within numerical tolerance across all three boundary roles (Fig.~@fig:12(c); max $|Delta A| = 1.1 times 10^(-11)$ m#super[2]): joint interfaces (6,409.86 m#super[2]), original exterior boundaries (2,253.92 m#super[2]), and excavation free faces ($663.45$ m#super[2] across 417 faces). Moreover, an independent spatial correspondence audit matching the 557 blocks purely by 3D volume-weighted centroid via Hungarian assignment—without sorting by volume—confirms a true 1:1 spatial bijection: centroid distance median $4.78 times 10^(-15)$ m (95th percentile $1.51 times 10^(-14)$ m, max $9.02 times 10^(-14)$ m), axis-aligned bounding-box $L_infinity$ error median $5.33 times 10^(-15)$ m (max $6.75 times 10^(-14)$ m), volume relative error median $4.23 times 10^(-15)$ (versus $4.09 times 10^(-15)$ under volume-sorted pairing; max $1.52 times 10^(-12)$), and *exact block-to-block adjacency-graph isomorphism* (1,442 / 1,442 neighbor pairs; 0 unmatched in either engine). On 108 of 557 blocks, raw face counts differ solely because coplanar boundary polygons are subdivided differently across identical physical faces.

Critically, the cumulative fracture sweep $k in [2, 26]$ (Fig.~@fig:12(d)) demonstrates the practical diagnostic power of pairing directed half-edge auditing with the optional BSP&Merge oracle. During development, an unguarded float64 dihedral-angle noise of $+10^(-16)$ rad at a pinch edge caused BRep at $k = 23$ to misclassify a valid separating face as a zero-angle slit and drop one block (351 vs. 352 in BSP&Merge)—an error that passed volume conservation alone. Cross-verification against BSP&Merge immediately isolated $k = 23$; after enforcing face-ID exclusion and angular-tolerance filtering on $0 degree "/" 2 pi$ pinch pairings, both engines converged identically through $k = 26$ (567 vs. 567 blocks).

#figure(
  image("images/fig12_tundemo204_dual_method_parity.svg", width: 100%),
  caption: [Real-scale Tunnel-26 dual-method parity ($20 times 20 times 20$ m, 26 finite joints, arched OCCT tunnel): (a) clean boundary-only 4-color 3D render of the approved 557-block BRep post-excavation model alongside isolated non-convex finite-joint Block \#343 ($2.43$ m#super[3], zero excavation faces, Z-buffer shaded 3D view showing the $270 degree$ concave notch and red re-entrant edge, $V \/ V_"hull" = 0.77$); (b) 1:1 log-log volume comparison across all 557 blocks spanning ten orders of magnitude (median relative difference $4.09 times 10^(-15)$, 95th percentile $6.37 times 10^(-14)$, maximum $1.52 times 10^(-12)$); (c) boundary-role total surface area parity across joint interfaces, exterior faces, and excavation free faces (417 faces, $663.45$ m#super[2]); (d) cumulative fracture sweep $k in [2, 26]$ highlighting the pre-fix $k = 23$ defect (351 vs. 352) caught by cross-verification prior to final 567-block convergence.],
  placement: auto,
) <fig:12>

Fig.~@fig:13 evaluates excavation lineage and concave tunnel carving. In Tunnel-26 (Fig.~@fig:13(a)), rock volume balance closes within numerical tolerance (reported residual $0.00$ m#super[3]\; 8,000.0 = 3,506.4 + 3,010.1 + 22.7 + 1,460.8 m#super[3]), with identical parent-to-child lineage between BSP&Merge and BRep: 458 unchanged blocks, 93 modified blocks, 3 split parents yielding 6 children, and 13 completely removed blocks ($18.3\%$ excavated volume). Across these classes, tunnel carving preferentially intersects larger blocks (median modified volume $7.37$ m#super[3] vs. $1.11$ m#super[3] unchanged). On the controlled oblique-joint benchmark T05, live concave horseshoe tunnel carving through OCCT (Fig.~@fig:13(b)) produces four valid watertight blocks with distinct excavation free-face and joint-cut provenance matching the analytical remaining volume exactly ($V = 0.89940$ m#super[3], $|Delta V| = 0.0$ m#super[3]).

To provide a solver-independent foundation for discontinuum modeling, the solver-neutral `rockblocks-json-npz` (p4.v1) bundle format was verified via full export–import round-trip tests across three scales: T02 ($28.5$ KB, $2$ ms write), T05+OCCT ($85.8$ KB, $3$ ms write), and full Tunnel-26 ($4.07$ MB comprising `model.json`, binary `geometry.npz`, and `lineage.json`; $90$ ms write). All three bundles pass SHA-256 manifest integrity verification and restore vertex coordinates with zero round-trip drift ($max |Delta x| = 0.0$ m), enabling direct $O(1)$-indexed initialization of pre-verified face-to-face contact adjacency without tolerance-sensitive face re-intersection at $t = 0$. Together with the verified JSON+NPZ bundle, this post-approval carving workflow preserves non-convex finite-joint notches (e.g., Block \#343), exact parent–child lineage, and explicit excavation free-face provenance—capabilities absent from standalone VTK mesh exports.

#figure(
  image("images/fig13_excavation_lineage_and_bundle.svg", width: 100%),
  caption: [Excavation lineage and concave carving verification: (a) equal-volume pre- versus post-excavation balance for Tunnel-26 (458 unchanged, 93 modified, 3 split into 6 children, 13 removed / 1,460.8 m#super[3] excavated; residual $0.00$ m#super[3]); (b) Z-buffer shaded PyVista 3D view of live OCCT concave horseshoe tunnel carving through oblique T05 blocks with tagged free faces (red) and internal oblique joints (teal), matching the exact remaining volume $0.89940$ m#super[3] ($|Delta V| = 0.0$ m#super[3]).],
  placement: auto,
) <fig:13>

== Computational Cost, Four-Way Diagnostic Coverage, and Verification Summary

Fig.~@fig:14 quantifies computational scaling of the standalone native C++20 implementation (compiled with Apple Clang 21.0.0, `-O3`, single-threaded on an Apple M4 Pro with 48 GB RAM), identifies pipeline stage costs, and reports verification outcomes across mutually exclusive diagnostic classes rather than a single pass/fail ratio. Consistent with the float64 design philosophy in Section~@sec:gaps, all vertex coordinates and polyhedral geometry remain standard IEEE-754 float64 (distinct from global exact-number coordinate representations such as #bare-cite(<Zheng2016>)); only local 2D/3D sign predicates (orientation, segment intersection, and plane-side tests) promote from a fast float64 filter to Shewchuk exact floating-point expansion arithmetic when near-collinear or near-coplanar cancellation occurs.

Along the semi-persistent Tunnel-26 prefix sweep $k in [2, 26]$ (Fig.~@fig:14(a)), full BRep reconstruction plus 14-check verification scales smoothly from $0.0041$ s at $k = 2$ (3 blocks) to $1.35$ s at $k = 26$ (567 blocks; $0.98$ s pure reconstruction + $0.37$ s verification, with face tracing accounting for $47.7\%$ and 14-check verification for $26.5\%$ in stage-level profiling), while the optional BSP&Merge reference oracle completes in $0.0001$–$0.065$ s. On a higher-density semi-persistent synthetic DFN ($k = 54$: three sets of 18 joints in a $20 times 20 times 20$ m#super[3] domain, finite radii $r in [11, 16]$ m, i.e., $r \/ L in [0.55, 0.80]$), BRep reconstructs and verifies all *4,516 blocks* ($8,000.0$ m#super[3], 14/14 checks PASS) in *$9.13$ s* ($6.31$ s reconstruction + $2.82$ s verification), matching the BSP&Merge oracle (4,516 vs. 4,516 blocks, $7,737$ intermediate BSP cells, $8,000.0$ m#super[3]) in $1.64$ s.

To map the structural applicability of both paradigms as a function of the fracture persistence ratio ($r \/ L$), Fig.~@fig:14(b) contrasts this semi-persistent regime against $k in [16, 96]$ small localized finite fractures ($r = 0.50$ m, $r \/ L = 0.025$) in the $20 times 20 times 20$ m#super[3] domain. Each case forms 9 blocks (8 corner wedges plus 1 intact host block intersected by $k - 8$ localized non-separating fractures, all 11 cases passing 14/14 checks and BSP&Merge oracle parity). In this sparse small-fracture regime, the scaling behavior inverts: because BRep restricts intersection work to physically meeting fracture polygons rather than splitting intact rock along infinite supporting planes, BRep plus 14-check verification exhibits near-linear local-intersection scaling ($0.021$ s → $0.102$ s, a $4.8 times$ increase over a $6 times$ growth in $k$), whereas BSP&Merge suffers cubic $O(k^3)$ supporting-plane cell growth ($0.0005$ s → $3.75$ s, a $7,490 times$ increase) to partition and re-merge intact rock, yielding a crossover at *$k approx 44$* and a *$36.7 times$ BRep speedup at $k = 96$* ($0.102$ s vs. $3.75$ s).

End-to-end tunnel excavation on Tunnel-26 (Fig.~@fig:14(c)) confirms that native OpenCASCADE Boolean carving (with face-provenance lookup tables cached once per excavation call) completes across all 567 blocks in just *$0.90$ s*, followed by $18.7$ s for mandatory post-carving 14-check re-verification ($95.4\%$ of the excavation stage) and $0.11$ s for SHA-256 JSON+NPZ bundle serialization and VTK export—yielding a complete verified end-to-end runtime of *$21.1$ s* from raw DFN input to carved, lineage-tracked, integrity-checked solver bundle. Per-check profiling ($18.2$ s summed across the 14 checks, with $approx 0.5$ s of approval-gate and run-to-run overhead) attributes the increase from $0.37$ s pre-excavation to $18.7$ s post-carving primarily to excavation-aware coverage exclusion ($16.3$ s, $89.6\%$), which performs per-vertex point-in-solid queries across all 557 blocks against the 38-sided concave tunnel solid, and pairwise non-convex interior overlap checking across the 417 tessellated excavation faces ($1.77$ s, $9.7\%$), while the remaining 12 checks complete in $0.12$ s ($0.7\%$) combined.

Across n = 134 structured paper-verification evaluations, the diagnostic outcome census (Fig.~@fig:14(d)) reconciles all 134 cases with their intended diagnostic categories (note that this table is a conformance tally across designed test classes, not an out-of-sample classifier accuracy estimate):
- SUCCESS (109 / $81.3\%$): Valid geometries passing all required watertightness, coverage, non-overlap, and area-balance gates.
- FAIL (13 / $9.7\%$): Fault-injected defective models (including compensating-error sweeps where $Sigma V = 1.000$ m#super[3]) reliably blocked by independent spatial checks.
- UNCERTAIN (8 / $6.0\%$): Near-tolerance edge cases—ultra-thin slabs ($t lt.eq 3 times 10^(-9)$ m), extreme acute wedges ($theta = (10^(-5)) degree$), and uncentered extreme translations—explicitly flagged instead of forced into false approvals or false failures.
- UNSUPPORTED (4 / $3.0\%$): Out-of-scope inputs (Core-profile 4-plane concurrence, 3-plane collinear axis, enclosed cavity, and unavailable OCCT) refused upfront.

#figure(
  image("images/fig14_runtime_and_outcome_taxonomy_cpp20.svg", width: 100%),
  caption: [Computational cost, persistence-ratio scaling crossover, and diagnostic coverage summary (native C++20, `-O3`, single-threaded on Apple M4 Pro): (a) semi-persistent joint scaling on Tunnel-26 ($k in [2, 26]$) where BSP&Merge benefits from low virtual-cell overhead; (b) small finite-joint crossover ($r \/ L = 0.025$, $k in [16, 96]$, 9 blocks: 8 corner wedges plus 1 host block with localized non-separating fractures) showing near-linear local-intersection BRep scaling versus cubic $O(k^3)$ BSP&Merge cell growth, crossing at $k approx 44$ and reaching a $36.7 times$ BRep speedup at $k = 96$ ($0.102$ s vs. $3.75$ s); (c) end-to-end C++20 pipeline breakdown on Tunnel-26 ($k = 26$, total $21.1$ s; pure OCCT cut $0.90$ s); (d) diagnostic outcome census across n = 134 structured conformance evaluations (109 SUCCESS, 13 FAIL, 8 UNCERTAIN, 4 UNSUPPORTED).],
  placement: auto,
) <fig:14>

#let tab_sec44 = table(
  columns: (1.2fr, 2.2fr, 2.1fr, 1.3fr),
  inset: 4.5pt,
  align: (left, left, left, left),
  stroke: (x, y) => 0.4pt + luma(160),
  [*Verification Tier*], [*Scope Covered*], [*Primary Evidence*], [*Status*],
  [Tier 1: Fast Unit & Regression],
  [Core topology, exact predicates, T06 thin slab, pinch-edge fix],
  [Automated unit & regression suite],
  [100% PASS],

  [Tier 2: System & Invariance],
  [Multi-plane, micro-resolution, cavity, area balance, invariance, OCCT, JSON+NPZ bundle I/O],
  [Table @tab:sec41_matrix–Table @tab:sec42_invariance, Fig.~@fig:8–Fig.~@fig:11, Fig.~@fig:13],
  [100% PASS],

  [Tier 3: Real-Scale Parity],
  [Tunnel-26 (26 joints, arched tunnel), BSP&Merge vs. BRep],
  [Fig.~@fig:12, Fig.~@fig:14 (567 → 557 blocks)],
  [14/14 PASS, 1:1 parity],
)

#figure(
  tab_sec44,
  kind: table,
  caption: [Three-tier verification summary consolidating automated unit/regression testing, controlled system benchmarks, and real-scale dual-method parity.],
  placement: auto,
) <tab:sec44_summary>

== External Comparison with Open-Source _UnBlocks_#super[_gen_] and Existing Methods

To complement internal BRep/BSP&Merge cross-verification with an external reference implementation, we compiled _UnBlocks_#super[_gen_] v1.0—a Python library with a compiled C++/Coin-OR CLP extension #cite(<Rasmussen2020>)—natively on the same machine from its official _SoftwareX_ source (`ElsevierSoftwareX/SOFTX_2020_237`, linked with Coin-OR CLP) and executed a structured three-stage comparison (Table @tab:unblocksgen_cmp): (i) *persistent-cut parity* across four analytical cases plus the real-scale Tunnel-26 plane set, (ii) *finite-DFN paradigm trade-offs*, and (iii) *concave arched-tunnel excavation*.

*Stage 1 — Persistent-cut parity (apples-to-apples baseline):* When all fractures are treated as infinite (persistent) planes, both frameworks match identically across every tested scale: orthogonal (T04, 8 vs. 8 blocks), non-orthogonal inclined (T05-oblique, 4 vs. 4 blocks), four-plane point concurrence (SV-D01, 14 vs. 14 blocks), a 1 μm thin slab (T06, 3 vs. 3 blocks under minimum insphere-radius filter minR = $10^(-9)$ m; 2 under default minR = 0.05 m), and the *real-scale Tunnel-26 plane set* (r = 40 m persistent span in _UnBlocks_#super[_gen_] versus persistent supporting-plane BSP without merging in our baseline: *747 vs. 747 blocks*, exact total volume 8,000.0000 m#super[3], min = $4.22 times 10^(-8)$ m#super[3], max = 325.65 m#super[3]). This exact match across five persistent benchmarks verifies both our input conversion and the numerical fidelity of _UnBlocks_#super[_gen_]'s single-level C++ LP solver (0.002–0.012 s on canonical cases; 1.203 s on Tunnel-26).

*Stage 2 — Effect of restoring finite fracture extents:* Keeping the exact same fracture planes and enforcing *finite fracture boundaries* isolates the core difference between the two paradigms. On non-penetrating test fractures (an interior circular disc $r = 0.2$ m and a half-span fracture $x <= 0.6$ m), _UnBlocks_#super[_gen_] retains 2 convex halves ($0.5$ m#super[3] each) by extending planes across the domain, whereas our framework preserves 1 intact block ($1.000$ m#super[3]) and the intact rock bridge. On Tunnel-26 (pre-excavation), enforcing finite extents reduces our partition from 747 persistent cells to *567 true finite-joint blocks*—eliminating 180 virtual-cut divisions (−24.1%) and retaining non-convex finite-joint notches such as Block \#343 ($V \/ V_"hull" = 0.77$) behind 14 independent verification checks.

*Stage 3 — Concave tunnel excavation:* _UnBlocks_#super[_gen_] excavates via triangulated Wavefront OBJ meshes (`excavate_RockMass()`), splitting each intersected block along *every triangle's plane* before removing blocks whose centroids lie inside the excavation mesh. Applying the exact 38-vertex arched tunnel profile of Tunnel-26 yields the *identical excavated rock volume* (1,460.7994 m#super[3], remaining 6,539.2006 m#super[3]) in 4.58 s. Because convex plane splitting fragments boundary blocks into multiple convex wedges, block count *increases* from 747 to 1,103 (+356, +47.7%) without boundary-role tags or parent–child lineage. By contrast, our post-verification OCCT Boolean carving keeps concave tunnel blocks intact (567 → 557 blocks, −10 net) while preserving explicit excavation free-face provenance (417 faces, 663.45 m#super[2]), exact lineage, and SHA-256-verified JSON+NPZ bundles. Together, these results show that compiled native C++20 finite-extent reconstruction ($0.98$–$1.04$ s pure BRep; $1.35$ s including 14-check verification; $0.065$ s BSP&Merge) matches or exceeds _UnBlocks_#super[_gen_]'s C++/CLP throughput ($1.20$ s on persistent planes) while additionally delivering verified finite-boundary, non-convex, and excavation-provenance ground truth ($0.90$ s pure OCCT cut plus $18.7$ s post-carving re-verification).

The preserved boundary-role metadata also supports a solver-independent geotechnical interpretation of the excavation perimeter. In the 557-block output, 99 blocks (17.77%) touch at least one excavation free face; together they occupy 3,032.830 m#super[3], or 46.38% of the remaining rock volume. These 99 blocks carry all 417 excavation faces (663.45 m#super[2]) while retaining finite-fracture boundaries and lineage. Thus, the distinction from the 1,103-block _UnBlocks_#super[_gen_] excavation is not only a block-count difference: the proposed bundle identifies the subset of rock blocks geometrically exposed to the tunnel without virtual plane splitting. A direct comparison of exposed-block volume for the _UnBlocks_#super[_gen_] result is not claimed here because the archived comparison did not retain a block-by-block exposed-volume bundle.

#let tab_unb = table(
  columns: (2.05fr, 1.3fr, 0.85fr, 1.12fr, 0.85fr, 1.35fr),
  inset: 3.8pt,
  align: (left, left, center, right, right, left),
  stroke: (x, y) => 0.4pt + luma(160),
  [*Stage / Benchmark*], [*Method / Setting*], [*Blocks*], [*Vol. (m#super[3])*], [*Time (s)*], [*Observation*],
  [S1: T04 (3 ortho. cuts)], [UnBlocks#super[gen] (C++)], [8], [1.000000], [0.009], [Exact (err = 0.0)],
  [S1: T05 (2 oblique cuts)], [UnBlocks#super[gen] (C++)], [4], [1.000000], [0.003], [Exact (err = 0.0)],
  [S1: SV-D01 (4-plane conc.)], [UnBlocks#super[gen] (C++)], [14], [1.000000], [0.012], [Exact (err = 0.0)],
  [S1: T06 (1 μm slab)], [UnBlocks#super[gen] (strict)], [3], [1.000000], [0.002], [Exact (err = 2.2e-16)],
  [S1: T06 (1 μm slab)], [UnBlocks#super[gen] (default)], [2], [1.000000], [0.002], [Sliver filtered (minR=0.05)],
  [S1: Tunnel-26 (persist.)], [UnBlocks#super[gen] (r=40)], [747], [8,000.000], [1.203], [Exact 747-block parity],
  [S1: Tunnel-26 (persist.)], [Ours (BSP, C++20)], [747], [8,000.000], [0.065], [Exact 747-block parity],
  [S2: Non-pen. disc ($r=0.2$)],
  [UnBlocks#super[gen] / Ours],
  [2 / 1],
  [1.000000],
  [#box([0.001 / #h(0.2em) —])],
  [Convex ext. vs. rock bridge],

  [S2: Tunnel-26 (finite)],
  [Ours (BRep / BSP&Merge)],
  [567],
  [8,000.000],
  [1.35 / 0.065],
  [−180 virtual cuts; 14/14 PASS],

  [S3: Tunnel-26 (+tunnel)], [UnBlocks#super[gen] (OBJ)], [1,103], [6,539.201], [4.575], [+356 wedges; no lineage],
  [S3: Tunnel-26 (+tunnel)], [Ours (OCCT, C++20)], [557], [6,539.201], [19.6], [−10 net; 0.90 s cut + 14-check],
)

#figure(
  tab_unb,
  kind: table,
  caption: [Three-stage quantitative comparison between open-source _UnBlocks_#super[_gen_] v1.0 (Python library with a compiled C++/Coin-OR CLP extension; #bare-cite(<Rasmussen2020>)) and the proposed framework (BRep / BSP&Merge). Stage 1 establishes exact parity across five persistent-cut cases—including real-scale Tunnel-26 (747 vs. 747 blocks, 8,000.0 m#super[3]); Stages 2–3 then isolate the exact effect of restoring finite fracture extents (747 → 567 blocks) and concave OCCT tunnel carving (567 → 557 vs. 747 → 1,103, identical excavated volume 1,460.7994 m#super[3]).],
  placement: auto,
) <tab:unblocksgen_cmp>

Table @tab:feature_matrix situates the proposed framework qualitatively alongside representative published methods across geometry fidelity, numerical strategy, verification rigor, excavation provenance, and reproducibility. Commercial solvers (e.g., 3DEC) and closed-source academic codes (_GeneralBlock_, _GeoSMA-3D_) are compared by published capability rather than direct execution because of licensing or source-availability constraints.

#let tab_feat = table(
  columns: (1.50fr, 0.68fr, 0.72fr, 0.68fr, 0.78fr, 0.68fr, 0.78fr, 0.68fr),
  inset: 3.3pt,
  align: (left, center, center, center, center, center, center, center),
  stroke: (x, y) => 0.4pt + luma(160),
  [*Method*],
  [*Non-Convex*],
  [*Rock Bridge*],
  [*Curved / UED*],
  [*Max Blocks#super[i]*],
  [*Indep. Gate*],
  [*Lineage / I/O*],
  [*Open Code*],

  [#cite(<Yu2009>, form: "prose") / #bare-cite(<Xia2015>)], [Yes], [Yes], [Disc], [Reported], [—], [—], [No],
  [#cite(<Jafari2013>, form: "prose")], [Yes], [Limited#super[a]], [Poly.], [172,272], [—], [—], [No],
  [#cite(<Boon2015>, form: "prose")], [Virt.#super[b]], [Virt.#super[b]], [Plane], [$> 20,000$], [—], [—], [No],
  [#cite(<Zheng2016>, form: "prose")], [Yes], [Yes], [Poly.#super[c]], [Reported], [—], [—], [No],
  [#cite(<Zheng2019>, form: "prose")], [Yes], [Yes#super[d]], [Disc/Poly.], [Reported], [—], [—], [No],
  [#cite(<Rasmussen2020>, form: "prose")], [No], [No], [Plane], [1,103#super[j]], [—], [VTK], [Yes],
  [#cite(<Yang2022>, form: "prose")], [Grid#super[e]], [Grid#super[e]], [Disc], [Reported], [—], [—], [No],
  [#cite(<Tian2026>, form: "prose")], [Yes], [Merge#super[f]], [UED], [Reported], [—], [—], [No],
  [*This study* \ *(BRep + BSP&Merge)*#super[h]], [*Yes*], [*Yes*], [*Poly.*], [*557*#super[j]], [*14-chk*], [*Yes / p4.v1*#super[g]], [*Public*],
)

#figure(
  tab_feat,
  kind: table,
  caption: [Qualitative capability and scale comparison across published 3D rock-block identification frameworks. #super[a]Regularization prunes dangling edges. #super[b]Virtual extensions carry intact-rock strength via linear programming (LP). #super[c]Exact rational arithmetic eliminates rounding drift. #super[d]Constructs interior fracture boundaries alongside outer shells. #super[e]Controlled by orthogonal virtual-grid resolution. #super[f]Notes integrated small-block treatment methods from earlier studies. #super[g]Solver-neutral JSON+NPZ bundle (schema version p4.v1). #super[h]Opt-in repair disabled by default; deterministic logged normalization applies in the Degeneracy-Enabled profile. #super[i]Largest reported block count in the cited paper ("Reported" where comparable scalar counts are not directly tabulated) versus #super[j]directly executed in this study on Tunnel-26. Dash (—) denotes not reported or not applicable.],
  placement: none,
) <tab:feature_matrix>


= Discussion <sec:discussion>

== Engine Roles, Scalability, and Computational Bottlenecks <sec:disc_engine>

On both Tunnel-26 ($k = 26$, 567 blocks) and the higher-density synthetic benchmark ($k = 54$, 4,516 blocks), the optional BSP&Merge reference oracle ($0.065$ s and $1.64$ s) runs faster than full BRep reconstruction plus 14-check verification ($1.35$ s and $9.13$ s; pure BRep $0.98$ s and $6.31$ s). Two factors explain this difference. First, the lightweight BSP&Merge oracle computes convex cell volumes and merged block counts without assembling the complete directed half-edge B-Rep topology and contact adjacency graph (14,573 shared interfaces at $k = 54$). Second, in both benchmarks the fracture radii are large relative to the domain ($r \/ L in [0.55, 0.80]$ at $k = 54$), so intermediate BSP cells ($7,737$) exceed the final block count ($4,516$) by only $1.71 times$—well below the combinatorial $O(k^3)$ cell-explosion threshold.

Nevertheless, BRep is intentionally designated as the *standard (primary) reconstruction engine*, with BSP&Merge serving strictly as a *verification control (optional reference oracle)*. Rather than claiming universal speed dominance, Fig.~@fig:14(a)–(b) defines a structural regime map governed by the fracture persistence ratio ($r \/ L$): BSP&Merge excels on moderate-size, semi-persistent networks ($r \/ L gt.tilde 0.5$) where virtual-cell overhead is small, whereas in sparse small-fracture networks ($r \/ L lt.double 1$, e.g., $r \/ L = 0.025$), extending finite fractures into infinite supporting planes drives cubic $O(k^3)$ intermediate cell growth—crossing over BRep at $k approx 44$ and becoming $36.7 times$ slower by $k = 96$ ($3.75$ s vs. $0.102$ s)—while BRep maintains near-linear local-intersection scaling because it constructs edges and faces solely where finite fracture polygons physically meet. Moreover, BRep produces a more compact boundary representation—yielding 14.8% fewer faces and 13.7% fewer face-uses than full BSP&Merge on the identical 557-block Tunnel-26 post-excavation partition (2,294 faces / 3,738 face-uses vs. 2,633 faces / 4,329 face-uses)—directly reducing downstream contact-detection and verification cost.

Stage-level profiling of the native C++20 implementation clarifies that pre-excavation reconstruction and 14-check verification are no longer a practical bottleneck ($1.35$ s at $k = 26$; $9.13$ s for 4,516 blocks at $k = 54$), and pure OCCT tunnel carving with cached face-provenance tables completes in just $0.90$ s. The sole remaining runtime hotspot in the end-to-end excavation workflow is single-threaded post-carving 14-check re-verification ($18.7$ s, $95.4\%$ of the excavation stage), dominated by per-vertex tunnel-exclusion and pairwise overlap queries that are embarrassingly parallel across blocks and candidate AABB pairs and thus straightforward to accelerate further via multi-threading while preserving the exact JSON+NPZ bundle contract.

== Two-Tier Scope Separation and Layer 2 Compatibility <sec:disc_layer>

From an engineering perspective, preserving sub-micrometer slabs ($t = 10^(-8)$ m), narrow rock-bridge gaps ($g = 10^(-9)$ m), or extreme acute wedges ($(3 times 10^(-5)) degree$) does *not* imply that such slivers should be passed unmodified into explicit dynamic DEM time-stepping, where they would collapse the critical timestep. Rather, under the two-tier architecture articulated in Section~@sec:gaps, Layer 1 certifies geometric ground truth without silent distortion; solver-specific simplifications such as small-block merging (cf. #bare-cite(<Tian2026>)) or convex sub-meshing can then be applied transparently as opt-in Layer 2 post-processing steps tailored to the target physics (e.g., DEM dynamics versus fracture-flow or localized rock-bridge stability analysis). Likewise, the solver-adapter interface exported with the verified bundle defines a solver-neutral protocol rather than a bundled DEM/DDA numerical solver, ensuring that geometry verification remains decoupled from downstream contact-mechanics formulations.

== Input Preservation, Numerical Abstention, and Equivalence Limits <sec:disc_limits>

A recurring source of hidden defects in float64 rock-block reconstruction is silent, uniform coordinate snapping that collapses thin slabs or seals intact rock bridges. Enforcing an explicit input-preservation policy—keeping opt-in repair disabled by default while scoping deterministic, logged normalization to the Degeneracy-Enabled profile—avoids unrecorded geometric alteration. Where float64 precision limits are genuinely reached (e.g., $t lt.eq 3 times 10^(-9)$ m, $theta = (10^(-5)) degree$, or uncentered translations $Delta gt.eq 10^(4)$ m), the four-way outcome contract (SUCCESS / FAIL / UNCERTAIN / UNSUPPORTED) replaces brittle binary pass/fail logic with explicit abstention, preventing distorted geometry from propagating downstream.

Two methodological limitations should be noted when interpreting dual-method equivalence. First, although BRep and BSP&Merge follow complementary reconstruction paths (bottom-up finite-extent tracing vs. top-down supporting-plane BSP plus merging) and proved effective at isolating subtle defects such as the $10^(-16)$ rad pinch-edge error at $k = 23$, they share upstream input parsing, volume integration, and the independent verification engine itself. Dual-engine parity therefore cannot exclude common-mode errors in those shared components; separate anchoring against analytical benchmarks (T00–T06, SV-D01) and independent spatial correspondence checks (confirming 1,442 / 1,442 exact adjacency isomorphism) remains essential. Second, the n = 134 diagnostic outcome census represents a conformance tally across structured verification classes rather than an out-of-sample classifier accuracy metric.

== External Comparability and Paradigm Trade-Offs <sec:disc_external>

Direct execution against open-source _UnBlocks_#super[_gen_] v1.0 #cite(<Rasmussen2020>) illustrates a clear engineering trade-off rather than a single dominant tool. On persistent planes (Stage 1), exact agreement across five benchmarks including real-scale Tunnel-26 (747 vs. 747 blocks, 8,000.0 m#super[3]) validates both implementations, with our native C++20 implementation matching or exceeding _UnBlocks_#super[_gen_]'s compiled C++/Coin-OR CLP throughput (0.065 s BSP&Merge and 0.98 s pure finite-extent BRep—1.35 s including 14-check verification—versus 1.20 s for persistent _UnBlocks_#super[_gen_]). On finite fractures and concave excavations (Stages 2–3), however, convex plane extension introduces 180 virtual cuts on Tunnel-26 and OBJ triangle-plane splitting increases excavated block count from 747 to 1,103 without boundary-role tags or parent–child lineage. By contrast, our pipeline preserves non-convex finite-joint notches (Block \#343, $V \/ V_"hull" = 0.77$), exact lineage, and SHA-256-verified JSON+NPZ bundles. More broadly, because many published finite-joint frameworks remain closed-source or commercial (Table @tab:feature_matrix), establishing open, executable finite-DFN benchmark suites with standardized spatial-bijection checks remains an important community priority.


= Conclusion

This study presented a verification-oriented framework for 3D polyhedral rock block identification from finite planar polygonal fractures, uniting an explicit input-preservation policy (bounded repair excluded from the default preservation mode; deterministic normalization scoped to the Degeneracy-Enabled profile), directed half-edge BRep reconstruction, an optional complementary BSP&Merge oracle, an independent 14-check verification protocol, and integrity-checked solver-neutral JSON+NPZ serialization. Evaluating the framework across all four research questions yields the following conclusions:

- *RQ1 (Soundness and Watertightness):* Across 59 automated verification and fault-injection tests (Table @tab:sec41_matrix), the pipeline constructs watertight, non-overlapping blocks with opt-in repair disabled—retaining thin slabs to $t = 10^(-8)$ m and acute wedges to $(3 times 10^(-5)) degree$—while transitioning safely to UNCERTAIN or UNSUPPORTED near float64 limits and out-of-scope degeneracies instead of forcing distorted geometry.
- *RQ2 (Deterministic Uniqueness and Partition Completeness):* All 22 input-order and representation invariance trials achieve bitwise-identical volumes (max $|Delta V| = 0.0$ m#super[3]), scale/rotation sweeps stay near machine epsilon, and dual-method cross-verification (BSP&Merge vs. BRep) confirms exact 1:1 parity across T00–T06 (7/7 cases) and Tunnel-26 (567 vs. 567 blocks pre-excavation, 557 vs. 557 blocks post-excavation, 1,442/1,442 adjacency isomorphism, max relative volume difference $1.52 times 10^(-12)$).
- *RQ3 (Rock-Bridge and Internal-Fracture Preservation):* Intact single-block connectivity is preserved across positive rock-bridge gaps down to $g = 10^(-9)$ m without premature snapping, and post-approval re-embedding preserves 100% of non-separating internal fracture area (0.375 / 0.375 m#super[2] in SV-M02; reported residual $0.00$ m#super[2] across SV-E04).
- *RQ4 (Excavation Carving, Solver Serialization, and Four-Way Reporting):* Concave OCCT tunnel carving in Tunnel-26 achieves volume balance within float64 tolerance (reported residual $0.00$ m#super[3]) and identical BSP&Merge/BRep lineage (458 unchanged, 93 modified, 3 split into 6 children, 13 removed), solver-neutral JSON+NPZ bundles round-trip with SHA-256 verification and zero coordinate drift, and n = 134 structured conformance evaluations map cleanly across SUCCESS, FAIL, UNCERTAIN, and UNSUPPORTED.

Separating strict input-preserving reconstruction from independent verification prevents silent topological corruption before models reach downstream discontinuum or block-based solvers, while pairing directed half-edges with orthogonal oracle auditing catches subtle $10^(-16)$ rad pinch-edge defects that scalar volume conservation misses. Implemented in standalone native C++20, the framework completes Tunnel-26 pre-excavation reconstruction and 14-check verification in $1.35$ s, full OCCT tunnel carving plus re-verification in $19.6$ s ($0.90$ s pure cut; $21.1$ s end-to-end), and a higher-density semi-persistent $k = 54$ finite DFN ($r \/ L in [0.55, 0.80]$, 4,516 blocks) in $9.13$ s ($1.64$ s for the lightweight BSP&Merge oracle). Across fracture persistence ratios ($r \/ L$), the two engines occupy complementary scaling regimes: while BSP&Merge is faster on semi-persistent networks with low virtual-cell overhead, in the sparse small-fracture regime ($r \/ L = 0.025$) BRep's near-linear local-intersection scaling crosses over BSP&Merge's cubic $O(k^3)$ supporting-plane cell growth at $k approx 44$ and achieves a $36.7 times$ speedup by $k = 96$ ($0.102$ s vs. $3.75$ s). Remaining limitations include single-threaded post-carving verification and restriction to finite planar polygonal inputs. Future work will address (i) multi-threaded parallelization of post-carving verification predicates for large-scale stochastic excavation models, (ii) direct analytical handling of curved fracture boundaries (e.g., UEDs) without polygonal approximation, and (iii) optional Layer 2 solver adapters integrating small-block merging and convex sub-meshing for coupled hydro-mechanical excavation simulations.

#heading(numbering: none)[CRediT Authorship Contribution Statement]

*M.K. Song:* Conceptualization, Methodology, Software, Validation, Formal analysis, Visualization, Writing – original draft. *J.K. Lee:* Methodology, Validation, Writing – review & editing. *C. Carranza-Torres:* Conceptualization, Formal analysis, Writing – review & editing. *Sean S.W. Lee:* Supervision, Project administration, Writing – review & editing.

#heading(numbering: none)[Declaration of Competing Interest]

The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.

#heading(numbering: none)[Funding]

This research did not receive any specific grant from funding agencies in the public, commercial, or not-for-profit sectors.

#heading(numbering: none)[Acknowledgements]

The authors gratefully acknowledge Prof. Jaejoon Song and Prof. Ki-Bok Min of Seoul National University, as well as Youngjin Shin, Juhwi Lim, and Jaehoon Jeong of Hyundai Engineering & Construction (Hyundai E&C), for generously providing the Tunnel-26 fracture-network and tunnel dataset used in this study.

#heading(numbering: none)[Code and Data Availability]

The native C++20 library (dual-mode header-only and static library with automated GoogleTest suites), benchmark definitions (T00–T06, Tunnel-26 / archived dataset `tundemo_204`, and $k = 54$), and companion verification tools (including spatial-parity auditing and p4.v1 bundle serialization) are publicly available under the MIT License at `https://github.com/drmksong/FJN-RockBlock` (release tag `v1.0.0`).

#bibliography("latex/refs.bib", style: "latex/apa.csl")
