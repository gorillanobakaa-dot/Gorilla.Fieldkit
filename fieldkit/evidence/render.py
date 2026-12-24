"""A checked research run as a report: what was claimed, on what, and what held - written by code, not by a model.

    fieldkit evidence render RECORD.jsonl|FINDINGS.md --out report.md|.docx|.pdf [--store DIR] [--run RUN]

Every claim keeps its lane, its tier or grade and its sources; every claim the check found a problem with is listed
first, as UNSUPPORTED, with the rule; one source behind several lanes is said once. With --store, each source shows
when it was fetched and the hash of what was read. Nothing is summarised, merged or reworded: the report is the
record, laid out.
"""
from pathlib import Path

from ..core import uilang
from . import record as recmod


def _scale(c):
    return c.get("grade") or c.get("tier") or "—"


def _words(lang):
    """-> w(key, **blanks): one fixed word of the report in `lang` (render_words.yaml, G17.50)."""
    return lambda key, **blanks: uilang.say(Path(__file__).with_name("render_words.yaml"), key, lang, **blanks)


def _sources(urls, store, run, w):
    """The last table: each source, and with a store when it was fetched and the hash of what was read."""
    if not store:
        return {"bullets": urls}
    snaps, rows = store.snapshots(), [[w("source"), w("fetched"), w("status"), w("content")]]
    for u in urls:
        s = store.latest(u, run, snaps)
        rows.append([u, s.get("fetched_at", ""), str(s.get("status", "")), s.get("sha256", "")[:16]] if s else
                    [u, w("not_fetched"), "", ""])
    return {"table": rows}


def blocks(records, result, store=None, run=None, lang="en"):
    w = _words(lang)
    run_rec = next((r for r in records if r.get("type") == "run"), {})
    lanes = [r for r in records if r.get("type") == "lane"]
    claims = [r for r in records if r.get("type") == "claim"]
    by_claim, by_lane = {}, {}
    for f in result["findings"]:
        if " claim " in f["where"]:
            by_claim.setdefault(f["where"], []).append(f)
        else:
            by_lane.setdefault(f["where"], []).append(f)
    unsupported = [c for c in claims if f"{c['lane']} claim {c['n']}" in by_claim]
    c = result["counts"]
    b = [{"heading": w("title", what=run_rec.get("question") or w("a_run")), "level": 1},
         {"paragraph": w("summary", lanes=c["lanes"], claims=c["claims"], urls=c["urls"], bad=len(unsupported),
                         hold=c["claims"] - len(unsupported), doctrine=c["doctrine"],
                         run=w("with_run", call=run_rec["call"]) if run_rec.get("call") else "",
                         store=w("with_store") if store else "")}]
    if unsupported:
        b += [{"heading": w("unsup_h"), "level": 2},
              {"paragraph": w("unsup_p")},
              {"table": [[w("lane"), "#", w("claim"), w("why")]] + [
                  [u["lane"], str(u["n"]), u.get("claim", ""),
                   "; ".join(f"{f['rule']}: {f['message']}" for f in by_claim[f"{u['lane']} claim {u['n']}"])]
                  for u in unsupported]}]
    lane_problems = [(where, f) for where, fs in by_lane.items() for f in fs]
    if lane_problems:
        b += [{"heading": w("broken_h"), "level": 2},
              {"bullets": [f"{where}: {f['message']}" for where, f in lane_problems]}]
    for ln in lanes:
        b.append({"heading": ln["lane"], "level": 2})
        if ln.get("uncovered"):
            b.append({"paragraph": w("uncovered")})
            continue
        basis = ln.get("basis") or {}
        if basis.get("evidence"):
            b.append({"paragraph": w("rests", evidence=basis["evidence"], grade=_scale(basis))})
        rows = [["#", w("claim"), w("grade"), w("sources"), w("check")]]
        for cl in (x for x in claims if x.get("lane") == ln["lane"]):
            key = f"{cl['lane']} claim {cl['n']}"
            rows.append([str(cl["n"]), cl.get("claim", ""), _scale(cl), "\n".join(cl.get("urls") or []) or
                         cl.get("evidence", ""), w("unsupported", rules=", ".join(sorted({f["rule"] for f in by_claim[key]})))
                         if key in by_claim else w("holds")])
        if len(rows) > 1:
            b.append({"table": rows})
        if ln.get("sources_tried"):
            b.append({"paragraph": w("tried")})
            b.append({"bullets": ln["sources_tried"]})
    notes = [n for n in result["notes"] if n["rule"] in ("same-source", "one-origin", "lane-uncovered")]
    if notes:
        b += [{"heading": w("notes"), "level": 2}, {"bullets": [f"{n['where']}: {n['message']}" for n in notes]}]
    urls = sorted({u for cl in claims for u in cl.get("urls") or []})
    if urls:
        b.append({"heading": w("sources"), "level": 2})
        b.append(_sources(urls, store, run, w))
    return b


def to_markdown(bl):
    out = []
    for x in bl:
        if "heading" in x:
            out.append("#" * int(x.get("level", 1)) + " " + x["heading"])
        elif "paragraph" in x:
            out.append(x["paragraph"])
        elif "bullets" in x:
            out.append("\n".join(f"- {i}" for i in x["bullets"]))
        elif "table" in x:
            t = x["table"]
            cell = lambda v: str(v).replace("|", "\\|").replace("\n", "<br>")
            out.append("\n".join(["| " + " | ".join(cell(v) for v in t[0]) + " |",
                                  "|" + "---|" * len(t[0])] + ["| " + " | ".join(cell(v) for v in r) + " |"
                                                               for r in t[1:]]))
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def _page_lang(out):
    """The language the reader chose. A Romanian .pdf is written in English: the PDF writer's own letters have no ș, ț, ă."""
    lang = uilang.pick()
    return "en" if lang == "ro" and str(out).lower().endswith(".pdf") else lang


def render(records, out, store=None, run=None, fetched=None):
    result = recmod.check(records, store=store, fetched=fetched, run=run)
    bl = blocks(records, result, store, run, _page_lang(out))
    out = str(out)
    if out.endswith(".md"):
        Path(out).write_text(to_markdown(bl), encoding="utf-8")
    else:
        from ..office import create as office_create
        kind = out.rsplit(".", 1)[-1].lower()
        if kind not in ("docx", "pdf"):
            raise ValueError(f"write .md, .docx or .pdf, not .{kind}")
        if kind == "pdf":       # the PDF writer takes headings, paragraphs and bullets: tables become bullets
            bl = [x if "table" not in x else {"bullets": [" | ".join(map(str, r)) for r in x["table"][1:]]} for x in bl]
        office_create.create({"type": kind, "blocks": bl}, out, force=True)
    return result
