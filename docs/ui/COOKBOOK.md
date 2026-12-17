# Terminal screens that people with dyslexia or ADHD can read (agent guide)

Source: the owner's TUI Cookbook (`Gorilla.Toolbox/TUI Cookbook`: accessibility handbook, visual comfort protocol,
production template, acceptance checklist). Copied and adapted; the Toolbox is read-only. Hex codes and screenshots of
all nine themes: `docs/ui/cookbook/README.md`. Code: `fieldkit/ui/theme.py`, data: `fieldkit/ui/palette.yaml`.

## The rules (a person and a model follow the same ones)

1. Colours come only from `fieldkit.ui.theme` (`paint(text, role)`, `sgr(role)`). Never write a raw `\x1b[..m` pair.
2. Text contrast at least 4.5:1, target 7:1. Focus at least 3:1. Remember: bold black is drawn grey in Windows Terminal.
3. Focus = a `>` marker plus a full-width band, never colour alone.
4. Warm light default (Warm Archival). No pure white, no pure black, no black-filled headers.
5. The action to take comes first, as one large plain line with the key letter in a box: `1. WHAT TO PRESS:  [ a ]`.
6. One key footer line, primary action first; the full key map sits behind `?`.
7. No blink, no motion.
8. `NO_COLOR`, `TERM=dumb`, a pipe, a file and `--json` give plain text (`theme.enabled()`).
9. It must work with no model and no network, in Windows Terminal, conhost and Linux terminals.

## Commands

- `fk theme` (also `fk tema`, `fk teme`, `fk culori`, `fk colores`): picker. Up/Down, Enter saves, Esc keeps.
- `fk theme list | ID | audit`. `fk theme audit` fails (exit 3) on any colour pair under 4.5:1 in the palettes or in
  the Fieldkit sources. CI runs it on Windows and Linux (`tests/test_ui_theme.py`).
- Pick per run: `FK_THEME=dusk-sepia`.
