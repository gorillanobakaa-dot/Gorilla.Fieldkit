---
name: fieldkit-tui
description: "Design or change any terminal screen (menu, review, report, picker) so a person with dyslexia or ADHD can read it: one theme, 4.5:1 contrast, a key box, no colour-only focus. Use before writing any colour escape code or TUI screen, headless or human."
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit; Python 3.11+ with PyYAML). Works offline."
---

# Readable terminal screens (fieldkit theme)

Read `docs/ui/COOKBOOK.md` (rules) and `docs/ui/cookbook/README.md` (nine themes, hex codes, screenshots).

1. Colour only through `fieldkit.ui.theme`: `paint(text, "press")`, roles masthead, section, command, row_focus, key,
   body, info, muted, success, warning, error. Never a raw ANSI pair.
2. The action goes first, with the key in a box: `[ a ]`. Focus is a `>` plus a band that fills its pane only (pane <= the 80-cell content column). Highlight only the words: a heading's colour covers its words plus one space each side, never edge to edge (G15.50; differs from the TUI Cookbook copy in Gorilla.Toolbox, which stays untouched).
3. Plain text when `theme.enabled()` is false (NO_COLOR, pipe, `--json`).
4. People in general hold about four things in mind (Cowan, 2001; Miller, 1956, had said seven), and they press a key twice. At most four things to hold per screen; one request opens one screen; a second press is the same one answer.
5. Check: `fk theme audit` (exit 3 = a pair is under 4.5:1). Pick a theme: `fk theme`.
If a command is refused, run `fieldkit tools find theme` and read its card.
