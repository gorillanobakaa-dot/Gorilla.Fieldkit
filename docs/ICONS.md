# Crisp icons for any project (`fk man icons`, `fieldkit icons crisp`)

One tool: `fieldkit/icons`. Flow: project `look` -> description (template, never a one-liner) -> picture on a plain solid
background -> background to full transparency -> trim the margin -> one master (1024 px or more) -> a Lanczos frame per
size -> checks. Size sets are data: `fieldkit/icons/sizes.yaml`. A project's own branding list is read from its source tree
(`crisp.branding_required`) and checked before the build (`crisp.branding_problems`).

Commands: `fieldkit icons crisp describe --name X`, `... describe --file F` (check), `... make PICTURE --out DIR`,
`... check ICON`, `... repair OLD.ico --out NEW.ico` (never overwrites the old file).

Why each rule:
- Transparent corners: a solid square behind the subject shows on the desktop and makes the emblem look smaller.
- Subject fills >= 90 % of the frame: empty margin shrinks the icon.
- Lanczos per size, never a nearest copy; a simplified small variant when 16 px turns to mush (edge score).
- No dark or light fringe at the soft edge.

## One mascot, a colour per product
`fieldkit/icons/palettes.yaml` holds each product's flames ([dark, mid, light]), keyed by the product name (Gorilla
Unleashed orange and blue, Gorilla OpenCode cyan, sensors.gorilla purple and pink, ...). Each project's `look.palettes`
names its own product with the same colours. `crisp.palette_problems` (run by `fieldkit cookbook check`) fails when two
products share a palette, a palette has no product name, or a project disagrees with the file. `crisp.recolour_profile`
turns a look into an icon kit profile (`fieldkit icons build`); the offline fallback takes the flames as its second
argument (`python gorilla_svg.py OUT.svg DARK,MID,LIGHT`).

## What not to do: PSUA (2026-12-21)
Gorilla PSUA's old `psua.ico` had every frame (16, 24, 32, 48, 256) with all four corners at alpha 255, 0 % semi-transparent
pixels, 26-39 % near-black opaque pixels. Check lines on it: `FAIL 256 px: corner pixels opaque (alpha 255, must be <= 8)`
for all five frames. Repaired from the 256 master: `AFTER PASS psua.fixed.ico`. Fixture: `tests/fixtures/psua_black_square.ico`.

Worked example of a good description: `fieldkit/icons/examples/worked-example-description.md`.
Not run: macOS (no runner here). Not yet merged into this tool: `visual/rasters.py`, `buildh/icons.py`, `buildh/images.py`,
`kits/firefox_scripts/dump_pe_icons.py` stay as callers until moved.
