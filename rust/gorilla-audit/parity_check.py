"""The checks behind tests/test_session_parity.py (G17.29 D0). problems(data) -> list of plain sentences; empty = fine.

An old reader may go only when every row of its command is `rust` (or `keep-python` with a reason). Three things fail:
  1. an old reader module is missing while parity.yaml still has a gap for its command;
  2. a capability of the code or of the inventory is missing from parity.yaml (it is regenerated and compared);
  3. a Rust verb named in parity.yaml is not in the built program's help (or, with no built program, in the help text of its source).
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "rust" / "gorilla-audit"
COMMANDS = ("relapse", "relapse-verify", "cost", "session-cost", "rotate", "agent-sessions", "sessions", "handoff", "harvest",
            "capture", "roundup", "teach", "metrics", "refusals", "kpi", "sessions-read", "sessions-where", "id")
MUST_HAVE = {   # the options Zero found as gaps (the brief) and the first wave
    "cost": ("--bill", "--date", "--mine", "--peer", "--since", "--until"),
    "session-cost": ("--live", "--warn-usd", "--doctor", "--interval", "--calls", "--assume", "--list"),
}
HELP_CONST = re.compile(r'const \w*HELP\w*: &str = "((?:[^"\\]|\\.)*)"', re.S)
STATUS = ("rust", "gap", "keep-python")


def binary():
    for n in ("gorilla-audit.exe", "gorilla-audit"):
        p = CRATE / "target" / "release" / n
        if p.is_file():
            return p
    return None


def rust_help(verb, exe):
    if exe:
        r = subprocess.run([str(exe), "help", verb.split()[0]], capture_output=True, text=True, timeout=60)
        return r.stdout + r.stderr
    # Not built here: the same help from its source. A module with its own HELP text (counters_w2c.rs) counts by that text
    # only, never by the options its parser mentions.
    out = [(CRATE / "src" / n).read_text(encoding="utf-8") for n in ("help.rs", "main.rs")]
    for f in sorted((CRATE / "src").glob("*.rs")):
        if f.name not in ("help.rs", "main.rs"):
            out += HELP_CONST.findall(f.read_text(encoding="utf-8"))
    return "\n".join(out)


def problems(data, exe=None, root=ROOT):
    out = []
    cmds = data.get("commands") or {}
    for c in COMMANDS:
        if c not in cmds:
            out.append(f"{c}: not in parity.yaml")
    waves = {str(w) for w in (data.get("waves") or {})}
    for name, c in cmds.items():
        have = {e["what"] for e in c["entries"]}
        for o in MUST_HAVE.get(name, ()):
            if o not in have:
                out.append(f"{name}: the capability {o} is missing from parity.yaml")
        gaps = [e for e in c["entries"] if e["status"] == "gap"]
        for m in c["modules"]:
            if not (root / m).is_file() and gaps:
                out.append(f"{name}: old reader {m} is gone but {len(gaps)} capability(ies) are still a gap")
        for e in c["entries"]:
            st = e["status"]
            if st not in STATUS:
                out.append(f"{e['id']}: status {st!r} is not one of {STATUS}")
            elif st == "gap" and str(e.get("wave")) not in waves:
                out.append(f"{e['id']}: a gap needs a wave that is listed under waves")
            elif st == "keep-python" and not e.get("why"):
                out.append(f"{e['id']}: keep-python needs the reason the owner can judge")
            elif st == "rust":
                if not (e.get("rust") and e.get("proof")):
                    out.append(f"{e['id']}: rust needs the verb and its proof run")
                else:
                    if e.get("proven_by"):                       # G17.29 wave 2: the test that proves it must exist
                        path, _, func = str(e["proven_by"]).partition("::")
                        func = re.match(r"\w+", func).group(0) if re.match(r"\w+", func) else func   # free words may follow the name
                        if not (root / path).is_file() or f"def {func}(" not in (root / path).read_text(encoding="utf-8"):
                            out.append(f"{e['id']}: proven_by {e['proven_by']} is not a test that exists")
                    text = rust_help(e["rust"], exe)
                    if e["rust"].split()[0] not in text or (e.get("flag") and e["flag"] not in text):
                        out.append(f"{e['id']}: `{e['rust']} {e.get('flag') or ''}` is not in the built program's help")
    return out


if __name__ == "__main__":
    import yaml
    bad = problems(yaml.safe_load((CRATE / "parity.yaml").read_text(encoding="utf-8")), binary())
    print("\n".join(bad) or "parity.yaml: no problems")
    sys.exit(3 if bad else 0)
