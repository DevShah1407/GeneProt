---
name: GeneProt
description: A mineral-paper specimen accession ledger for traceable genomic evidence.
colors:
  evidence-teal: "#174b46"
  evidence-teal-bright: "#1f625b"
  graphite-register: "#202725"
  mineral-paper: "#f2efe6"
  raised-paper: "#faf8f1"
  deep-paper: "#e4dfd2"
  provisional-amber: "#a96420"
  provisional-wash: "#ead7b8"
  ink: "#272d2b"
  muted-ink: "#56615c"
  hairline: "#b9beb7"
  dark-hairline: "#77807c"
typography:
  display:
    fontFamily: "Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "clamp(3.25rem, 8vw, 6rem)"
    fontWeight: 600
    lineHeight: 0.94
    letterSpacing: "-0.04em"
  body:
    fontFamily: "Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.6
  data-label:
    fontFamily: "SFMono-Regular, Cascadia Code, Roboto Mono, Consolas, monospace"
    fontSize: "0.6875rem"
    fontWeight: 700
    lineHeight: 1.4
    letterSpacing: "0.07em"
rounded:
  square: "0"
spacing:
  xs: "8px"
  sm: "16px"
  md: "24px"
  lg: "32px"
  xl: "64px"
components:
  button-primary:
    backgroundColor: "{colors.evidence-teal}"
    textColor: "{colors.raised-paper}"
    rounded: "{rounded.square}"
    padding: "12px 18px"
    typography: "{typography.data-label}"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.evidence-teal}"
    rounded: "{rounded.square}"
    padding: "10px 12px"
    typography: "{typography.data-label}"
  field:
    backgroundColor: "{colors.deep-paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.square}"
    padding: "10px 12px"
    typography: "{typography.data-label}"
---

# Design System: GeneProt

## Overview

**Creative North Star: "The Specimen Accession Ledger"**

GeneProt looks like a bound research register opened beside a clean evidence plate: warm mineral paper, a graphite navigation spine, deep-teal accession marks, amber provisional notices, and strict ruled alignment. The interface earns trust through visible source state, changing denominators, and complete records rather than through clinical polish or decorative genomic imagery.

The system is dense but not crowded. Large headings establish the current research surface; fine monospaced labels identify measurements, states, and provenance. Desktop keeps the stage rail beside the evidence; tablet portrait and phone collapse to a single reading column before the work area becomes cramped.

The release refinement raises data labels to 11px and scientific table/control text to 12–13px, strengthens supporting-text contrast, and gives interactive controls a 44px minimum target. Upload errors use a narrow red rule as a semantic error signal, not decorative card treatment. The paper, graphite and teal identity remains unchanged.

**Key Characteristics:**

- Warm paper surfaces beside one graphite registration rail.
- Hairline rules and square controls instead of rounded dashboard cards.
- Deep teal for inspectable evidence; amber only for provisional or cautionary state.
- Tabular numerals, stable source labels, and explicit unavailable states.
- Restrained motion with a complete reduced-motion path.

## Colors

The palette is a warm archival neutral field with one cool evidence voice and one scarce caution voice.

### Primary

- **Evidence Teal:** the authoritative color for headings, numeric evidence, active navigation, and selected records.
- **Evidence Teal Bright:** the hover/active lift for teal controls.

### Secondary

- **Provisional Amber:** source markers, caution text, and focus emphasis.
- **Provisional Wash:** broad but quiet warning fields where the limitation itself is content.

### Neutral

- **Graphite Register:** persistent rails and mastheads.
- **Mineral Paper:** page field.
- **Raised Paper:** reading sheets and high-contrast content fields.
- **Deep Paper:** drawers, filters, and secondary evidence surfaces.
- **Ink / Muted Ink:** primary and supporting text.
- **Hairline / Dark Hairline:** the registration grid and structural separators.

**The Two-Voice Rule.** Teal means inspectable evidence; amber means provisional state or caution. Do not introduce another semantic accent without a new product state.

## Typography

**Display Font:** local-first interface sans stack

**Body Font:** the same sans stack
**Label/Mono Font:** SFMono/Cascadia/Roboto Mono/Consolas stack

**Character:** broad, compressed sans headings sit against small instrument-like data labels. The application deliberately uses no remote font request so the private local workspace remains offline-capable; weight, scale, and disciplined tracking carry the identity.

### Hierarchy

- **Display** (600, up to 6rem, 0.94): one surface-defining heading per viewport.
- **Headline** (600, 2.25–4.5rem, 0.96): section and analysis-view titles.
- **Title** (600–700, 1.25–1.75rem, 1.05): evidence groups and table headings.
- **Body** (400, 0.875–1rem, 1.55–1.65): explanatory copy, normally capped near 70 characters.
- **Data label** (700, 0.4375–0.625rem, tracked uppercase): actual source, state, measurement, navigation, or field metadata only.

**The Measurement Rule.** Monospace is reserved for values, identifiers, lifecycle state, navigation coordinates, and provenance—not for decorative technical atmosphere.

## Layout

The desktop workspace is a bound register: a 248px graphite rail and a flexible evidence field. Evidence sheets use ruled grids, aligned headers, and tables rather than floating cards. Public and research surfaces use asymmetrical columns and marginal notes from the same system.

At 1080px the evidence drawer moves below the table. At 820px the workspace rail collapses and filters become a two-column sheet. At 600px and below, research navigation becomes horizontally scrollable and supporting registers become a single column. Wide tables remain locally scrollable; the document itself must never overflow.

Spacing follows an 8px base rhythm. Related labels and values are tight; section transitions are generous. Headings receive more space above than below.

## Elevation & Depth

The system is flat by default. Depth comes from paper-tone changes, border hierarchy, and the contrast between graphite binding and mineral sheets. The printable report alone uses a diffuse ambient shadow while viewed on screen; the shadow disappears in print.

**The Ruled-Surface Rule.** Use a border or a tonal layer to establish hierarchy. Never combine a decorative outline and heavy shadow around dashboard-like cards.

## Shapes

Controls, tables, sheets, and status fields are square. The brand mark is an authored geometric SVG; the live-source marker may be circular while the archived-source marker is a rotated square. One-pixel rules are the canonical stroke. Pills, soft rounded cards, and ornamental blobs do not belong in this system.

## Components

### Buttons

- **Shape:** square with a one-pixel rule.
- **Primary:** evidence teal on raised paper or reversed teal fill for the main action.
- **Hover / Focus:** a restrained teal value shift; focus is a visible two-pixel amber outline with four-pixel offset.
- **Secondary:** transparent, compact, and labelled with a real action.

### Inputs / Fields

- **Style:** grouped into one ruled filter sheet with deep-paper fill.
- **Focus:** the global amber focus outline remains visible; browser controls retain native semantics.
- **Error / Disabled:** errors name the problem and do not replace the result area with archived data.

### Navigation

Navigation is small, underlined, and monospaced because it functions as a coordinate system. The active item uses teal and heavier underline weight. Tablet/phone navigation scrolls horizontally rather than wrapping into a crowded menu.

### Source Banner

Every run begins with an explicit source banner. Archived demonstration uses amber and “original calculations preserved”; live analysis uses teal and names the local worker. Do not infer source from color alone.

### Evidence Register

Complete tables, denominator lineage, stage rail, selected-evidence drawer, and accessible chart alternatives form one connected record. Zero is formatted numerically; missing and unscored values use words.

## Do's and Don'ts

### Do:

- **Do** preserve the graphite-rail/mineral-sheet composition across research tools.
- **Do** keep source state, provisional status, and denominator scope visible without relying on color alone.
- **Do** use one-pixel hairlines, square controls, and tabular alignment.
- **Do** collapse the workspace before controls or tables force document-level overflow.
- **Do** provide reduced-motion, print, keyboard-focus, empty, error, and unavailable states.

### Don't:

- **Don't** turn evidence groups into a grid of interchangeable rounded cards.
- **Don't** use gradients, glow shadows, pills, glass effects, or decorative genomic imagery.
- **Don't** use amber as a general highlight or teal as proof of scientific confidence.
- **Don't** hide exclusions, null values, archived/live state, or the changing denominator.
- **Don't** add a remote font, analytics script, or image dependency to the private workspace by default.
