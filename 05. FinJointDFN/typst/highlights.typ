#set page(
  paper: "a4",
  margin: (x: 2.2cm, y: 2.2cm),
)
#set text(
  font: ("Helvetica", "Arial"),
  size: 11pt,
  fill: rgb("#1F2937"),
)

#block(
  width: 100%,
  stroke: (bottom: 1.5pt + rgb("#1E3A5F")),
  inset: (bottom: 8pt),
  below: 16pt,
)[
  #text(size: 16pt, weight: "bold", fill: rgb("#1E3A5F"))[Highlights]
  #linebreak()
  #v(3pt)
  #text(size: 9.5pt, style: "italic", fill: rgb("#4B5563"))[
    Topology-Verified 3D Rock-Block Reconstruction from Finite Fracture Networks
  ]
]

#set list(marker: text(fill: rgb("#3D70B2"), weight: "bold")[•], spacing: 11pt)

- Input-preserving BRep engine reconstructs 3D blocks from finite fractures.
- Independent 14-check gate separates valid, failed, uncertain, unsupported.
- BRep and BSP&Merge achieve 1,442/1,442 exact neighbor parity on real DFN.
- Post-verification OCCT carving keeps lineage and 99 exposed tunnel blocks.
- Open-source MIT code and SHA-256 p4.v1 bundles ensure reproducibility.
