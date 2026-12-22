"""The checks behind tests/test_session_parity.py (G17.29 D0). problems(data) -> list of plain sentences; empty = fine.

    python rust/gorilla-audit/parity_check.py            # exit 0 no problems, 3 problems
    python rust/gorilla-audit/parity_check.py --wave 1   # also 3 while a row of that wave is a gap or has no proven_by

An old reader may go only when every row of its command is `rust` (or `keep-python` with a reason). Four things fail:
  1. an old reader module is missing while parity.yaml still has a gap for its command;
  2. a capability of the code or of the inventory is missing from parity.yaml (it is regenerated and compared);
  3. a Rust verb named in parity.yaml is not in the built program's help (or, with no built program, in the help text of its source);
  4. a row's proven_by names a test that is not in the repository.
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
    # Not built here: the same help from its source: help.rs is all help; any other module counts by its HELP text only,
    # never by the options its parser mentions.
    src = CRATE / "src"
    out = [(src / "help.rs").read_text(encoding="utf-8")]
    for f in sorted(src.glob("*.rs")):
        if f.name != "help.rs":
            out += HELP_CONST.findall(f.read_text(encoding="utf-8"))
    return "\n".join(out)


def test_exists(ref, root=ROOT):
    """`tests/test_x.py::test_name` -> is that function in that file?"""
    path, _, name = str(ref).partition("::")
    f = root / path
    return bool(name) and f.is_file() and f"def {name.split('[')[0]}(" in f.read_text(encoding="utf-8")


def proof_files(data):
    """Every test file that parity.yaml names as a proof. The CI job that builds the program runs exactly these: they skip
    where the program is not built, so a file missing from that run is a proof nobody ever made (2026-12-22: 12 of 13)."""
    return sorted({str(e["proven_by"]).partition("::")[0] for c in (data.get("commands") or {}).values()
                   for e in c["entries"] if e.get("proven_by")})


def proof_problem(returncode, output, files):
    """-> why this pytest run over `files` proves nothing, or ''."""
    if not files:
        return "parity.yaml names no proof"
    if returncode != 0:
        return "an old reader and the Rust program differ (see the failures above)"
    skipped = [ln for ln in output.splitlines() if ln.startswith("SKIPPED") and "gorilla-audit" in ln]
    return f"{len(skipped)} proof(s) skipped with the program built: nothing was compared" if skipped else ""


def wave_open(data, wave):
    """What still keeps a wave from being finished, one sentence per row."""
    rows = [e for c in data["commands"].values() for e in c["entries"] if str(e.get("wave")) == str(wave)]
    return ([f"wave {wave}: no such wave in parity.yaml"] if not rows else
            [f"{e['id']}: still a gap" for e in rows if e["status"] == "gap"]
            + [f"{e['id']}: rust without a proven_by test" for e in rows if e["status"] == "rust" and not e.get("proven_by")])


def problems(data, exe=None, root=ROOT):
    out = []
    cmds = data.get("commands") or {}
    for c in COMMANDS:
        if c not in cmds:
            out.append(f"{c}: not in parity.yaml")
    waves = {str(w) for w in (data.get("waves") or {})}
    for h in data.get("hooks") or []:
        if h["status"] == "gap":
            out.append(f"hook {h['name']}: still a gap")
        elif h["status"] == "keep-python" and not h.get("why"):
            out.append(f"hook {h['name']}: keep-python needs the reason the owner can judge")
        elif h["status"] == "rust" and not (h.get("proof") and h.get("proven_by")):
            out.append(f"hook {h['name']}: rust needs its proof and a test that runs it")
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
            if e.get("proven_by") and not test_exists(e["proven_by"], root):
                out.append(f"{e['id']}: proven_by names a test that does not exist: {e['proven_by']}")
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
                    text = rust_help(e["rust"], exe)
                    if e["rust"].split()[0] not in text or (e.get("flag") and e["flag"] not in text):
                        out.append(f"{e['id']}: `{e['rust']} {e.get('flag') or ''}` is not in the built program's help")
    return out


def main(argv=None):
    import argparse

    import yaml
    a = argparse.ArgumentParser(description="Is parity.yaml true?")
    a.add_argument("--wave", help="also fail while this wave has a gap or an unproven row")
    a = a.parse_args(argv)
    data = yaml.safe_load((CRATE / "parity.yaml").read_text(encoding="utf-8"))
    bad = problems(data, binary())
    left = wave_open(data, a.wave) if a.wave else []
    print("\n".join(bad + left) or "parity.yaml: no problems" + (f"; wave {a.wave} is finished" if a.wave else ""))
    if left:
        print(f"wave {a.wave}: {len(left)} row(s) open")
    return 3 if bad or left else 0


if __name__ == "__main__":
    sys.exit(main())
