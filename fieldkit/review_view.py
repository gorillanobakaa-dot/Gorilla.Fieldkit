"""fk review at scale (G15.50): one line per item, grouped by project, and the "if you say yes" page.

Line: KIND  PROJECT  DATE  title.  JOB = the owner must do it; DECIDE = a yes/no choice; IDEA = parked, never runs
a command. Plain text only, no model, no network: the same on Windows and Linux (VISION test 6). Numbers on the
impact page are never invented: what no tool measured says NOT measured."""
import re
import shlex
import shutil
from pathlib import Path

from .ui import theme

KINDS = ("JOB", "DECIDE", "IDEA")
KIND_ROLE = {"JOB": "command", "DECIDE": "info", "IDEA": "muted"}   # theme.py roles, never raw ANSI
W_KIND, W_PROJECT, W_DATE = 6, 16, 10
NOT_MEASURED = "NOT measured"
SCREEN_LINES = 40            # the overview must fit one screen: past this it says where to go

def kind_of(e):
    """-> JOB, DECIDE or IDEA for a review entry."""
    if e.get("type") == "idea":
        return "IDEA"
    raw = e.get("raw") or {}
    return "DECIDE" if (raw.get("options") or raw.get("choice") or e.get("words")) else "JOB"

def project_of(e):
    raw = e.get("raw") or {}
    return (str(raw.get("project") or "").strip() or "Fieldkit")

def date_of(e):
    raw = e.get("raw") or {}
    return str(raw.get("added") or raw.get("date") or "")[:10] or "undated"

def row(e, k=None, color=False):
    """One list line, fixed columns: `KIND  PROJECT  DATE  title` (an idea reads `IDEA parked 2026-12-15`)."""
    kind = kind_of(e)
    tag = kind.ljust(W_KIND)
    if color:
        tag = theme.paint(tag, KIND_ROLE[kind], True)
    when = ("parked " + date_of(e)) if kind == "IDEA" else date_of(e)
    num = f"{k:>3}. " if k is not None else ""
    return f"{num}{tag} {project_of(e)[:W_PROJECT].ljust(W_PROJECT)} {when.ljust(W_DATE + 7 if kind == 'IDEA' else W_DATE)} {e['title']}"

def select(es, project=None, kind=None):
    out = [e for e in es if (not project or project_of(e).lower() == project.lower())
           and (not kind or kind_of(e) == kind.upper())]
    return sorted(out, key=lambda e: (project_of(e).lower(), KINDS.index(kind_of(e))))

def counts(es):
    c = {}
    for e in es:
        c[project_of(e)] = c.get(project_of(e), 0) + 1
    return dict(sorted(c.items(), key=lambda kv: (-kv[1], kv[0].lower())))

def overview(es, project=None, kind=None, limit=SCREEN_LINES, color=False, width=80):
    """The default screen on the shared layout (fieldkit/ui/layout.py): top = every project's count and the filter,
    middle = one selector row per item (jobs before ideas, one header per project), bottom = status and keys."""
    from .ui import layout
    if not es:
        return layout.state_page("empty", "nothing waits for you")
    head = " | ".join(f"{p} {n}" for p, n in counts(es).items())
    shown = select(es, project, kind)
    out = layout.top(f"{len(es)} waiting.  {head}", {"project": project, "kind": kind}, width, color)
    last = None
    used = 0
    for e in shown:
        if used >= limit - 4 and not project and not kind:
            break
        if project_of(e) != last:
            last = project_of(e)
            out += ["", layout._paint(f"{last.upper()} ({sum(1 for x in shown if project_of(x) == last)})", "section", color)]
            used += 2
        out.append(layout.selector(row(e, None, False), e is shown[0], False, width, color))
        used += 1
    if used < len(shown) + len({project_of(x) for x in shown}):
        out.append(layout._paint("... more. See one project: fk review --project NAME; only jobs: fk review --kind JOB",
                                 "muted", color))
    try:
        from .method import mistakes
        w = mistakes.waiting()
        if w:
            out.append(layout._paint(f"{len(w)} mistake(s) not yet verified fixed (fieldkit/method/mistakes.yaml)",
                                     "muted", color))
    except Exception:
        pass
    return out + layout.bottom(f"{len(shown)} line(s) shown. ? = all keys (fk review --keys)", width, color)

def parts(es, project=None, kind=None):
    """-> (title, body, hint) of the review list for layout.show: the count in the title, the rows grouped under a capital
    heading per project, the key line as the hint (what to type next)."""
    lines = overview(es, project, kind, color=False, width=100)
    if len(lines) < 4:
        return "fk review: nothing waits for you", lines, "Next: fk review --list shows it again; fk inbox for the rest"
    return ("fk review: " + lines[0].split("  ")[0], [lines[1]] + lines[2:-1],
            "Next: fk review at a terminal opens one. Keys: " + lines[-1] + "; --json for a script")

def as_json(es, project=None, kind=None):
    """The same list for an agent: every line with its kind, project, date, ref and the verb to open it."""
    return [{"ref": e["ref"], "kind": kind_of(e), "project": project_of(e), "date": date_of(e), "title": e["title"],
             "command": e.get("command") or "", "show": f"fk review --show {e['ref']}"} for e in select(es, project, kind)]

def _measured():
    """-> {name: text} for numbers a tool can give; anything missing says NOT measured."""
    return {"ram": NOT_MEASURED, "cpu": NOT_MEASURED, "disk": NOT_MEASURED}

def impact_page(e):
    """The "if you say yes" page: fixed headings, every one filled; an unmeasured number says NOT measured."""
    raw = e.get("raw") or {}
    m = _measured()
    cmd = (e.get("command") or "").strip()
    steps = [f"The item closes as approved."] if kind_of(e) != "IDEA" else ["The idea becomes a plan row with a brief."]
    if cmd:
        steps.append(f"Then this command runs (shown last): {cmd}")
    added = raw.get("added_to_fieldkit") or "none known (not stated by the filer)"
    vision = raw.get("vision") or "not stated by the filer"
    merge = raw.get("merge_effect") or "none known (not stated by the filer)"
    other = raw.get("touches") or "none known"
    good = raw.get("approve_effect") or e.get("if_approve") or "-"
    bad = raw.get("bad") or "no downside stated"
    no = raw.get("leave_effect") or e.get("if_leave") or "It stays on the list."
    undo = raw.get("undo") or ("Yes: fk undo reverses it." if kind_of(e) != "IDEA" else "Yes: the idea stays in the log.")
    out = [f"{kind_of(e)}  {project_of(e)}  {date_of(e)}  {e['title']}", "",
           "What happens when you press yes", *("  " + s for s in steps), "",
           "What gets added to Fieldkit (hooks, loops, checks, refusals)", f"  {added}", "",
           "Your goal and the vision (the five tests)", f"  {vision}", "",
           "Merging speed on GitHub", f"  {merge}", "",
           "Other projects it touches", f"  {other}", "",
           "Your computer (4 GB laptop)", f"  RAM: {m['ram']}", f"  CPU: {m['cpu']}", f"  Disk per day: {m['disk']}", "",
           "Good", f"  {good}", "Bad", f"  {bad}", "",
           "If you say no", f"  {no}", "",
           "Can it be undone", f"  {undo}"]
    return out

INTERACTIVE = [(re.compile(r"\bship\s+doctor\b.*--loosen\b"), "--yes")]   # a known verb that asks y/N -> its non-interactive form

def prompt_problem(cmd):
    """-> why a command would stop and ask the owner (a known interactive verb without its --yes form), else ''."""
    for pat, flag in INTERACTIVE:
        if pat.search(cmd or "") and flag not in (cmd or "").split():
            return f"it asks questions; add {flag} (fk review passes the owner's approval on)"
    return ""

def with_yes(cmd):
    """The command as fk review runs it: each known interactive verb gets its --yes form."""
    for pat, flag in INTERACTIVE:
        if pat.search(cmd or "") and flag not in (cmd or "").split():
            cmd = cmd.rstrip() + " " + flag
    return cmd

def dry_problem(e):
    """-> '' when the command looks safe to run, else one plain line why it would fail (no run, no change)."""
    cmd = (e.get("command") or "").strip()
    if not cmd:
        return ""
    if kind_of(e) == "IDEA":
        return "an idea never carries a command"
    if re.search(r"(?i)\bgit\s+apply\b", cmd) and "--check" not in cmd:
        m = re.search(r"git\s+apply\s+(?:-\S+\s+)*(\S+)", cmd)
        if not m:
            return "git apply without a patch file"
        patch = Path(m.group(1).strip("'\""))
        if not patch.is_file():
            return f"patch file {patch} is missing"
        from . import proc as fkproc
        r = fkproc.run(["git", "apply", "--check", str(patch)], capture_output=True, text=True)
        if r.returncode:
            return "the patch does not apply: " + (r.stderr or r.stdout).strip().splitlines()[0][:120] if (r.stderr or r.stdout).strip() else "the patch does not apply"
    try:
        w = shlex.split(cmd)
    except ValueError:
        return "the command has unbalanced quotes"
    if w and re.search(r"(?i)\brunas\b|administrator", cmd):
        import sys
        if sys.platform == "win32" and not _is_admin():
            return "needs an Administrator window"
    return ""

def _is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False

def dry_report(chosen):
    """-> [(ref, why)] for the chosen entries whose command would fail."""
    return [(e["ref"], p) for e in chosen if (p := dry_problem(e))]
