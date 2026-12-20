"""Render the 30-second README demo as one small animated SVG (G16.2).

No video tool, no network, no model: plain text in, an SVG out (SMIL animation, about 10 KB,
far under the 2 MB limit). A browser or GitHub shows it moving; a reader that cannot animate
shows scene 1 as the still picture. Alt text lives in ALT and goes into the README.

Run: python -m fieldkit.demosvg [OUT.svg] [--still OUT-still.svg]
"""
from __future__ import annotations

import sys
from xml.sax.saxutils import escape

W, H = 1366, 768
TOTAL = 30.0
ALT = ("A 30-second terminal demo. First, 'fk what my laptop is too hot' lists the matching tool. "
       "Then 'fk inbox' shows one list: arrow keys move, Enter opens an item, a key answers it. "
       "Last, 'fk theme' shows the colour choices. Every step has a plain-words caption.")

# (seconds, caption, command, output lines)
SCENES = [
    (10, "Say what you want in your own words. Fieldkit finds the tool.",
     "fk what my laptop is too hot",
     ["Check the fan and the heat of this laptop  (tool)",
      "    Shows the temperature and whether the fan works.",
      "    NEXT: fieldkit cards show thermal"]),
    (12, "Everything that waits for you is in one list. Arrows move, Enter opens, a key answers.",
     "fk inbox",
     ["Inbox: 2 items wait for you",
      "> 1. Approve the new theme?          [Enter] open",
      "  2. Update finished, nothing to do  [Enter] open",
      "Keys: up/down  Enter=open  a=yes  f=no  q=leave"]),
    (8, "Pick colours that are easy on your eyes. One command.",
     "fk theme",
     ["Theme: calm (high contrast, no colour-only signs)",
      "  1. calm   2. dark   3. light   4. mono",
      "Saved. Every Fieldkit screen now uses it."]),
]


def _scene(i: int, start: float, dur: float, cap: str, cmd: str, out: list[str]) -> str:
    k1, k2 = start / TOTAL, (start + dur) / TOTAL
    if k1 > 0:  # hidden until k1, shown until k2, hidden again
        vals, kt = "0;0;1;1;0;0", f"0;{k1:.4f};{k1+0.0001:.4f};{k2:.4f};{k2+0.0001:.4f};1"
    else:
        vals, kt = "1;1;0;0", f"0;{k2:.4f};{k2+0.0001:.4f};1"
    lines = [f'<text x="60" y="190" class="c">$ {escape(cmd)}</text>']
    for j, t in enumerate(out):
        lines.append(f'<text x="60" y="{250 + 52 * j}" class="o">{escape(t)}</text>')
    return (f'<g id="scene{i + 1}" opacity="{1 if i == 0 else 0}">'
            f'<animate attributeName="opacity" values="{vals}" keyTimes="{kt}" dur="{TOTAL}s" '
            f'repeatCount="indefinite"/>'
            f'<rect x="0" y="640" width="{W}" height="128" fill="#fff6c8"/>'
            f'<text x="60" y="715" class="cap">{escape(cap)}</text>' + "".join(lines) + "</g>")


def render(still: bool = False) -> str:
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-labelledby="t d"><title id="t">Fieldkit in 30 seconds</title>'
            f'<desc id="d">{escape(ALT)}</desc>'
            '<style>text{font-family:Consolas,Menlo,monospace}.c{font-size:34px;fill:#9fe8a0}'
            '.o{font-size:28px;fill:#f0f0f0}.cap{font-size:30px;fill:#1a1a1a;font-family:sans-serif}</style>'
            f'<rect width="{W}" height="{H}" fill="#14161a"/>')
    if still:
        d, cap, cmd, out = SCENES[0]
        lines = [f'<rect x="0" y="640" width="{W}" height="128" fill="#fff6c8"/>',
                 f'<text x="60" y="715" class="cap">{escape(cap)}</text>',
                 f'<text x="60" y="190" class="c">$ {escape(cmd)}</text>']
        lines += [f'<text x="60" y="{250 + 52 * j}" class="o">{escape(t)}</text>' for j, t in enumerate(out)]
        return head + "".join(lines) + "</svg>"
    t, parts = 0.0, []
    for i, (d, cap, cmd, out) in enumerate(SCENES):
        parts.append(_scene(i, t, d, cap, cmd, out))
        t += d
    return head + "".join(parts) + "</svg>"


def main(argv: list[str]) -> int:
    out = argv[0] if argv and not argv[0].startswith("--") else "docs/demo/fieldkit-demo.svg"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(render())
    if "--still" in argv:
        with open(argv[argv.index("--still") + 1], "w", encoding="utf-8", newline="\n") as f:
            f.write(render(still=True))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
