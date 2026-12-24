# Terminal screens that people with dyslexia or ADHD can read (agent guide)

Source: the owner's TUI Cookbook (`Gorilla.Toolbox/TUI Cookbook`: accessibility handbook, visual comfort protocol,
production template, acceptance checklist). Copied and adapted; the Toolbox is read-only. Hex codes and screenshots of
all nine themes: `docs/ui/cookbook/README.md`. Code: `fieldkit/ui/theme.py`, data: `fieldkit/ui/palette.yaml`.

## The rules (a person and a model follow the same ones)

1. Colours come only from `fieldkit.ui.theme` (`paint(text, role)`, `sgr(role)`). Never write a raw `\x1b[..m` pair.
2. Text contrast at least 4.5:1, target 7:1. Focus at least 3:1. Remember: bold black is drawn grey in Windows Terminal.
3. Focus = a `>` marker plus a band filling its pane only (pane <= 80 cells), never colour alone; headings highlight only their words (G15.50).
4. Warm light default (Warm Archival). No pure white, no pure black, no black-filled headers.
5. The action to take comes first, as one large plain line with the key letter in a box: `1. WHAT TO PRESS:  [ a ]`.
6. One key footer line, primary action first; the full key map sits behind `?`.
7. No blink, no motion.
8. `NO_COLOR`, `TERM=dumb`, a pipe, a file and `--json` give plain text (`theme.enabled()`).
9. People in general hold about four things in mind (Cowan, 2001; Miller, 1956, had said seven), and they press a key twice. At most
   four things to hold per screen; one request, one screen, one answer. A second press inside it is the same answer.
10. It must work with no model and no network, in Windows Terminal, conhost and Linux terminals.

## Commands

- `fk theme` (also `fk tema`, `fk teme`, `fk culori`, `fk colores`): picker. Up/Down, Enter saves, Esc keeps.
- `fk theme list | ID | audit`. `fk theme audit` fails (exit 3) on any colour pair under 4.5:1 in the palettes or in
  the Fieldkit sources. CI runs it on Windows and Linux (`tests/test_ui_theme.py`).
- Pick per run: `FK_THEME=dusk-sepia`.

## Screen layout (one module: `fieldkit/ui/layout.py`)

Three regions on every screen. TOP: what this is and the filter. MIDDLE: the work, one row per choice, the focused row
has a `>` and a band filling its pane only. BOTTOM: status, then ONE key line (primary action first); `?` shows every key.
Read-only text screens (`fk --help`, `fk man`, the models menu, `fk what`) use `layout.show(title, body, hint)`.
At a real terminal you get the title and the hint line; in a pipe, a job, CI, `NO_COLOR` or `TERM=dumb` you get the
bare body, so a model reads the same words a person sees. Every key has a command: `fk review --json`, `fk man NAME`,
`fk models menu --json`, `fk theme list --json`.

## Text and spacing (handbook, short)

- One purpose per screen, named in everyday words. The next action comes before the long list.
- Two spaces left and right, one blank row between groups, one thin rule only where a boundary is needed.
- Check 60x20, 80x24 and a large font. Too small says so and says what to do (`layout.state_page`).
- Empty, loading and error screens each say the next step.
- Sentence case, aligned columns, no ligature fonts, no emoji as the only meaning.

## Comfort protocol (short)

- No blink, no motion, no animation, no flashing; a static status changes at most once a second.
- A held arrow stops at the end: no wrap-around (`theme.pick` clamps).
- Repaint in place: cursor home, then erase to the end of each line. Never wipe the whole screen on a key.
- Keep focus where it is while work runs; show one line "working" and the result when done.

## Acceptance checklist (a person, or `fk theme audit` where it says CHECKED)

1. CHECKED: no colour pair under 4.5:1, no hand-written colour code, no blink, no wipe inside a loop, a NO_COLOR path.
2. Open the screen with no model and no network: the next step is on it.
3. Press Esc or Q: you leave, nothing changed.
4. Colour off: the order, labels and the `>` marker are the same.
5. A model runs the same actions with the commands in the key map, with `--json` or plain text.

## Measured cost

`fk man`, `fk --help`: one print, no loop, no timer, no new process; RAM is the Python start-up already paid by `fk`
(measured on the L15: `fk man` peaks at 45 MB and finishes in about 0.6 s, far under the 4 GB budget). The picker repaints only on a key.

## The audit measures what a person sees (G15.49, fourth run)

`fk theme audit --layout` RUNS each screen (NO_COLOR, width 100, one page 30 lines) and fails it when:
**too-long** (over 30 lines and not paged), **wide-line** (over 100 characters; wrap with a hanging indent), **no-title**,
**no-sections** (over 12 list lines with no capital-letter heading), **no-gap** (a heading with no blank line before it),
**no-keybox** (the screen does not end with a rule line and `Next: ...`). Each rule has a mutation test
(tests/test_ui_measure.py) and the old `fk help` wall (tests/fixtures/fk_help_wall.txt) must fail it.
The 30 and 100 are the handbook's; the "list over 12 items is grouped" limit is Zero's brief, not the handbook's.
`fk help` shows 12 groups (fieldkit/desk/help_groups.yaml: data, one line each); `fk help GROUP` one group; `fk help --all`
every command, grouped; each has `--json`. `fk man NAME`: NAME, WHAT IT DOES, HOW, OPTIONS, WHY, ERRORS, SEE ALSO.
