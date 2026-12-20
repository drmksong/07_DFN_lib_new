#let textfont = ("New Computer Modern","Cascadia Code", "STIX Two Text",  "GungSeo", "NEXON Lv2 Gothic", "Noto Sans KR"
)
#let mathfont = ("New Computer Modern Math", "STIX Two Math")

// #let textfont = ("Cascadia Code PL","XITS", "STIX Two Text", "New Computer Modern")
// #let mathfont = ("XITS Math", "STIX Two Math", "New Computer Modern Math")


#let font-size = (
  script: 7pt,
  footnote: 8pt,
  small: 10pt,
  normal: 11pt,
  author: 11pt,
  title: 15pt,
)

#let review = (
  indent: 1.5em,
  type: "review",
  margins: (left: 36.75mm, right: 36.75mm, top: 48.5mm, bottom: 48.5mm),
  leading: 1.1em,
  above: 1.6em,
  below: 1.3em,
  spacing: 2em,
  footer-descent: 20%
)

#let preprint = (
  indent: 1.5em,
  type: "preprint",
  margins: (left: 36.75mm, right: 36.75mm, top: 51.0mm, bottom: 71.8mm),
  leading: 0.5em,
  above: 1.4em,
  below: 0.85em,
  spacing: 1.75em,
  footer-descent: 20%
)

#let one-p = (
  indent: 1.5em,
  type: "1p",
  margins: (left: 37.5mm, right: 37.5mm, top: 45.2mm, bottom: 47.9mm),
  leading: 0.5em,
  above: 1.4em,
  below: 0.85em,
  spacing: 1.75em,
  footer-descent: 5%
)

#let three-p = (
  indent: 1.5em,
  type: "3p",
  margins: (left: 22.8mm, right: 22.8mm, top: 22.8mm, bottom: 22.3mm),
  leading: 0.5em,
  above: 1.4em,
  below: 0.85em,
  spacing: 1.75em,
  footer-descent: 8%
)

#let four-p = (
  indent: 1.5em,
  type: "4p",
  margins: (left: 22.8mm, right: 22.8mm, top: 22.8mm, bottom: 22.3mm),
  leading: 2.0em,
  above: 1.6em,
  below: 1.3em,
  spacing:1.75em,
  footer-descent: 8%
)

#let five-p = (
  indent: 1.24em,
  type: "5p",
  margins: (left: 12.9mm, right: 12.9mm, top: 80pt, bottom: 80pt),
  leading: 0.5em,
  above: 1.25em,
  below: 0.85em,
  spacing: 1.5em,
  footer-descent: 10%
)

#let isappendix = state("isappendix", false)
