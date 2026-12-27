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
SCREEN_LINES = 40            # the overview must fit one screen: past this it says where to go

def _w(key, lang=None, **blanks):
    """One fixed sentence in the chosen language (review_words.yaml, G17.50); English in a pipe, a job or `--json`."""
    from .core import uilang
    return uilang.say(Path(__file__).with_name("review_words.yaml"), key, lang, **blanks)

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

def _day(e, lang=None):
    """The entry's date for a person; the word for a missing one in the chosen language (`--json` reads date_of)."""
    day = date_of(e)
    return _w("undated", lang) if day == "undated" else day

def row(e, k=None, color=False):
    """One list line, fixed columns: `KIND  PROJECT  DATE  title` (an idea reads `IDEA parked 2026-12-15`)."""
    kind = kind_of(e)
    tag = kind.ljust(W_KIND)
    if color:
        tag = theme.paint(tag, KIND_ROLE[kind], True)
    when, width = _day(e), W_DATE
    if kind == "IDEA":
        parked = _w("parked")
        when, width = f"{parked} {when}", W_DATE + len(parked) + 1
    num = f"{k:>3}. " if k is not None else ""
    return f"{num}{tag} {project_of(e)[:W_PROJECT].ljust(W_PROJECT)} {when.ljust(width)} {e['title']}"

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
        return layout.state_page("empty", _w("nothing_waits_lc"))
    head = " | ".join(f"{p} {n}" for p, n in counts(es).items())
    shown = select(es, project, kind)
    out = layout.top(_w("n_waiting", n=len(es)) + f"  {head}", {"project": project, "kind": kind}, width, color)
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
        out.append(layout._paint(_w("more"), "muted", color))
    try:
        from .method import mistakes
        w = mistakes.waiting()
        if w:
            out.append(layout._paint(_w("mistakes", n=len(w)),
                                     "muted", color))
    except Exception:
        pass
    return out + layout.bottom(_w("lines_shown", n=len(shown)), width, color)

def parts(es, project=None, kind=None):
    """-> (title, body, hint) of the review list for layout.show: the count in the title, the rows grouped under a capital
    heading per project, the key line as the hint (what to type next)."""
    lines = overview(es, project, kind, color=False, width=100)
    if len(lines) < 4:
        return "fk review: " + _w("nothing_waits_lc"), lines, _w("next_empty")
    return ("fk review: " + lines[0].split("  ")[0], [lines[1]] + lines[2:-1],
            _w("next_list") + lines[-1] + _w("next_json"))

def as_json(es, project=None, kind=None):
    """The same list for an agent: every line with its kind, project, date, ref and the verb to open it."""
    return [{"ref": e["ref"], "kind": kind_of(e), "project": project_of(e), "date": date_of(e), "title": e["title"],
             "command": e.get("command") or "", "show": f"fk review --show {e['ref']}"} for e in select(es, project, kind)]

def impact_page(e, lang=None):
    """The "if you say yes" page: fixed headings, every one filled; an unmeasured number says NOT measured."""
    from .review import _tr                  # review imports this module: read at call time
    raw = e.get("raw") or {}
    cmd = (e.get("command") or "").strip()
    w = lambda key, **b: _w(key, lang, **b)   # noqa: E731 - the page's language, chosen once
    steps = [w("step_closes")] if kind_of(e) != "IDEA" else [w("step_idea")]
    if cmd:
        steps.append(w("step_command", cmd=cmd))
    added = raw.get("added_to_fieldkit") or w("none_known_filer")
    vision = raw.get("vision") or w("not_stated")
    merge = raw.get("merge_effect") or w("none_known_filer")
    other = raw.get("touches") or w("none_known")
    if raw.get("refuses"):
        other += " | Refuses: " + str(raw["refuses"])
    good = raw.get("approve_effect") or _tr(e.get("if_approve"), lang) or "-"
    bad = raw.get("bad") or w("no_downside")
    no = raw.get("leave_effect") or _tr(e.get("if_leave"), lang) or w("stays_on_list")
    undo = raw.get("undo") or (w("undo_yes") if kind_of(e) != "IDEA" else w("undo_idea"))
    nm = w("not_measured")
    out = [f"{kind_of(e)}  {project_of(e)}  {_day(e, lang)}  {e['title']}", "",
           w("h_press_yes"), *("  " + s for s in steps), "",
           w("h_added"), f"  {added}", "",
           w("h_vision"), f"  {vision}", "",
           w("h_merge"), f"  {merge}", "",
           w("h_other"), f"  {other}", "",
           w("h_computer"), f"  RAM: {nm}", f"  CPU: {nm}", f"  {w('disk_day')}: {nm}", "",
           w("good"), f"  {good}", w("bad"), f"  {bad}", "",
           w("h_no"), f"  {no}", "",
           w("h_undo"), f"  {undo}"]
    return out

INTERACTIVE = [(re.compile(r"\bship\s+doctor\b.*--loosen\b"), "--yes")]   # a known verb that asks y/N -> its non-interactive form

def prompt_problem(cmd):
    """-> why a command would stop and ask the owner (a known interactive verb without its --yes form), else ''."""
    for pat, flag in INTERACTIVE:
        if pat.search(cmd or "") and flag not in (cmd or "").split():
            return f"it asks questions; add {flag} (fk review passes the owner's approval on)"
    return ""

SYSTEM = None            # tests name a system here; None = this one (sys.platform)
which = shutil.which     # tests put a finder here
#: `Start-Process ... -Verb RunAs`: Windows asks for one click on its own prompt; nothing is typed
CLICK = re.compile(r"(?i)-Verb\s+RunAs\b")
#: a PowerShell command by its first word: a Verb-Noun name (Start-Process), `&` or a `$variable`
POWERSHELL = re.compile(r"^(?:[A-Za-z]+-[A-Za-z]+|&|\$\S+)$")


def system():
    import sys
    return SYSTEM or sys.platform


def powershell(cmd):
    """-> the program and arguments that run a PowerShell command (Start-Process, Set-Service), or None when `cmd`
    starts with a program or this is not Windows. The owner's commands are PowerShell there, and cmd.exe, which ran
    every approved command, cannot run them (2026-12-25: two approved items ran nothing, journal "not runnable")."""
    first = (cmd or "").split(None, 1)[:1]
    if system() != "win32" or not first or not POWERSHELL.match(first[0]) or which(first[0]):
        return None
    shell = which("powershell") or which("pwsh")
    return [shell, "-NoProfile", "-Command", cmd] if shell else None


def with_yes(cmd):
    """The command as fk review runs it: each known interactive verb gets its --yes form."""
    for pat, flag in INTERACTIVE:
        if pat.search(cmd or "") and flag not in (cmd or "").split():
            cmd = cmd.rstrip() + " " + flag
    return cmd

#: the reasons in English for logic and journals; a person's language is read from review_words.yaml (d_*)
DRY = {"d_idea": "an idea never carries a command", "d_nopatch": "git apply without a patch file",
       "d_missing": "patch file {patch} is missing", "d_noapply": "the patch does not apply",
       "d_noapply_why": "the patch does not apply: {why}", "d_unbal": "the command has unbalanced quotes",
       "d_admin": "needs an Administrator window"}

def dry_problem(e, said=False):
    """-> '' when the command looks safe to run, else one plain line why it would fail (no run, no change). English,
    or the person's language when it is shown (said=True); English never opens the words table."""
    cmd = (e.get("command") or "").strip()
    if not cmd:
        return ""
    key, blanks = ("d_idea", {}) if kind_of(e) == "IDEA" else _patch_problem(cmd) or _shell_problem(cmd) or ("", {})
    if not key:
        return ""
    return _w(key, **blanks) if said else DRY[key].format(**blanks)

def _patch_problem(cmd):
    """-> (key of DRY, its blanks) for a `git apply` that would fail, else None."""
    if not re.search(r"(?i)\bgit\s+apply\b", cmd) or "--check" in cmd:
        return None
    m = re.search(r"git\s+apply\s+(?:-\S+\s+)*(\S+)", cmd)
    if not m:
        return "d_nopatch", {}
    patch = Path(m.group(1).strip("'\""))
    if not patch.is_file():
        return "d_missing", {"patch": patch}
    from . import proc as fkproc
    r = fkproc.run(["git", "apply", "--check", str(patch)], capture_output=True, text=True)
    first = (r.stderr or r.stdout).strip() if r.returncode else ""
    if first:
        return "d_noapply_why", {"why": first.splitlines()[0][:120]}
    return ("d_noapply", {}) if r.returncode else None

def _shell_problem(cmd):
    """-> (key of DRY, its blanks) for unbalanced quotes, or for a command that needs an Administrator window here."""
    try:
        parts = shlex.split(cmd)
    except ValueError:
        return "d_unbal", {}
    asks = CLICK.sub("", cmd)        # a command that opens the Windows prompt itself needs no Administrator window
    if parts and re.search(r"(?i)\brunas\b|administrator", asks) and system() == "win32" and not _is_admin():
        return "d_admin", {}
    return None

def _is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False

def dry_report(chosen):
    """-> [(ref, why)] for the chosen entries whose command would fail."""
    return [(e["ref"], p) for e in chosen if (p := dry_problem(e))]
