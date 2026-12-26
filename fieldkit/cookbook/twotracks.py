"""G19.203: the procedure `document-two-tracks`, the one text every project cookbook and the skeleton carry. Every
step runs in the project's own folder on its own two documents (docs/FOR-EVERYONE.md, docs/FOR-DEVELOPERS.md)."""

LAYMAN, DEV = "docs/FOR-EVERYONE.md", "docs/FOR-DEVELOPERS.md"


def procedure(systems=("linux", "windows")):
    s = list(systems)
    steps = [
        ("D1", "Plan: read what each document must say, for everyone and for developers.", "fieldkit docs guide",
         "fieldkit project check", "D2", "a person or a model writes the text"),
        ("D2", f"Write: fill {LAYMAN} (short plain sentences) and {DEV}; remove the line `STATUS: starting text` from each when done.",
         "fieldkit project fix", "fieldkit project check --written", "D3", "gap:G19.203"),
        ("D3", "Page: write docs/opening.md (what it is, should you get it, why it matters), then compose the page from the two documents.",
         f"fieldkit release-page compose --opening docs/opening.md --layman {LAYMAN} --developer {DEV} --out docs/page.md",
         "fieldkit release-page check docs/page.md", "D4", "gate:release-gate"),
        ("D4", "Check: both documents read plainly and every number comes from the project's own sources (README.md).",
         f"fieldkit docs release --source README.md --layman-doc {LAYMAN} --developer-doc {DEV}",
         f"fieldkit docs release --source README.md --layman-doc {LAYMAN} --developer-doc {DEV}", None, "gate:release-gate"),
    ]
    out = []
    for sid, does, run, check, nxt, enf in steps:
        e = {"none": enf} if sid == "D1" else enf
        out.append({"id": sid, "does": does, "run": run, "check": check, "systems": s, "next": nxt, "enforced_by": [e]})
    return {"id": "document-two-tracks", "title": "Write the two documents: one for everyone, one for developers", "steps": out}
