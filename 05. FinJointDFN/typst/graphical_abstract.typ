#set page(
  width: 12in,
  height: 6.0in,
  margin: (x: 0.32in, y: 0.28in),
  fill: white,
)
#set text(
  font: ("Helvetica", "Arial"),
  size: 8.6pt,
  fill: rgb("#1F2937"),
)

// Colors unified with manuscript figures
#let navy = rgb("#1E3A5F")
#let blue = rgb("#3D70B2")
#let teal = rgb("#1B8A8A")
#let green = rgb("#2F855A")
#let bg_card = rgb("#F3F6FA")
#let bg_teal = rgb("#ECF7F7")
#let border = rgb("#CBD5E1")
#let muted = rgb("#4B5563")

// Header bar
#block(
  width: 100%,
  fill: navy,
  radius: 5pt,
  inset: (x: 14pt, y: 8pt),
  below: 9pt,
)[
  #grid(
    columns: (1fr, auto),
    align: (left + horizon, right + horizon),
    [
      #text(size: 13pt, weight: "bold", fill: white)[
        Topology-Verified 3D Rock-Block Reconstruction from Finite Fracture Networks
      ]
    ],
    [
      #text(size: 8.2pt, fill: rgb("#CBD5E1"))[
        Computers and Geotechnics  ·  MIT Open Source (`FJN-RockBlock`)
      ]
    ],
  )
]

// Main 3-column horizontal flow
#grid(
  columns: (2.35in, 0.22in, 4.90in, 0.22in, 3.67in),
  align: (top, horizon, top, horizon, top),

  // Column 1: Problem / Failure Modes
  block(
    width: 100%,
    height: 4.50in,
    fill: bg_card,
    stroke: 0.8pt + border,
    radius: 5pt,
    inset: 9pt,
  )[
    #text(size: 9.6pt, weight: "bold", fill: navy)[1. Why Verification Matters]
    #v(3pt)
    #line(length: 100%, stroke: 0.8pt + blue)
    #v(6pt)
    #image("images/fig2_topological_failure_modes_hybrid.svg", width: 100%)
    #v(6pt)
    #set list(marker: text(fill: blue, weight: "bold")[•], spacing: 4.5pt)
    #text(size: 7.5pt)[
      - *Micro-gaps* break closure ($V-E+F!=2$); uniform snapping destroys thin slabs & rock bridges
      - *Multi-plane / pinch noise* ($10^(-16)$ rad) silently drops or duplicates blocks
      - *Volume check ($Delta V = 0$)* misses compensating overlap + void defects
      - *Finite joints & tunnels* create non-convex / higher-genus ($g >= 1$) geometry
    ]
  ],

  // Arrow 1 -> 2
  align(center + horizon)[#text(size: 18pt, weight: "bold", fill: blue)[→]],

  // Column 2: System Architecture (v2 — clean, zero overlap)
  block(
    width: 100%,
    height: 4.50in,
    fill: white,
    stroke: 0.9pt + blue,
    radius: 5pt,
    inset: 8pt,
  )[
    #text(size: 9.6pt, weight: "bold", fill: navy)[2. Input-Preserving Dual-Engine & 14-Check Gate]
    #v(3pt)
    #line(length: 100%, stroke: 0.8pt + blue)
    #v(4pt)
    #align(center)[
      #image("images/fig1_system_architecture_v2.svg", width: 97%)
    ]
  ],

  // Arrow 2 -> 3
  align(center + horizon)[#text(size: 18pt, weight: "bold", fill: teal)[→]],

  // Column 3: Verified Results & Takeaways
  block(
    width: 100%,
    height: 4.50in,
    fill: bg_teal,
    stroke: 0.8pt + teal,
    radius: 5pt,
    inset: 9pt,
  )[
    #text(size: 9.6pt, weight: "bold", fill: teal)[3. Verified Real-Scale Results (`tundemo_204`)]
    #v(3pt)
    #line(length: 100%, stroke: 0.8pt + teal)
    #v(5pt)
    #align(center)[
      #image("images/fig12_tundemo204_dual_method_parity.svg", width: 84%)
    ]
    #v(7pt)
    // KPI pills
    #grid(
      columns: (1fr, 1fr),
      gutter: 5pt,
      block(width: 100%, fill: white, stroke: 0.7pt + teal, radius: 4pt, inset: (x: 4pt, y: 6pt))[
        #align(center)[
          #text(size: 9.8pt, weight: "bold", fill: navy)[1,442 / 1,442]
          #linebreak()
          #text(size: 6.4pt, fill: muted)[Exact neighbor isomorphism]
        ]
      ],
      block(width: 100%, fill: white, stroke: 0.7pt + green, radius: 4pt, inset: (x: 4pt, y: 6pt))[
        #align(center)[
          #text(size: 9.8pt, weight: "bold", fill: green)[567 → 557]
          #linebreak()
          #text(size: 6.4pt, fill: muted)[vs. 1,103 convex wedges]
        ]
      ],
      block(width: 100%, fill: white, stroke: 0.7pt + blue, radius: 4pt, inset: (x: 4pt, y: 6pt))[
        #align(center)[
          #text(size: 9.8pt, weight: "bold", fill: blue)[99 blocks]
          #linebreak()
          #text(size: 6.4pt, fill: muted)[Exposed perimeter (46.4% vol.)]
        ]
      ],
      block(width: 100%, fill: white, stroke: 0.7pt + navy, radius: 4pt, inset: (x: 4pt, y: 6pt))[
        #align(center)[
          #text(size: 9.8pt, weight: "bold", fill: navy)[p4.v1 + SHA-256]
          #linebreak()
          #text(size: 6.4pt, fill: muted)[0.0 m round-trip drift]
        ]
      ],
    )
    #v(6pt)
    #align(center)[
      #text(size: 6.7pt, fill: muted)[
        *14/14 checks PASS* · 283 unit · 59 system · 49 invariance · `k = 23` caught
      ]
    ]
  ],
)

#v(5pt)
#align(center)[
  #text(size: 7.5pt, fill: muted)[
    Code & Verification Suite: #strong[https://github.com/drmksong/FJN-RockBlock] (MIT License, release `v1.0.0`)  ·  Layer 1 solver-neutral geometric & topological foundation
  ]
]
