"""Run the e2e scripts of ONE pack on this machine, each by name (job e2e-pack of tests.yml; planned by ci_e2e.py).

    python .github/ci_e2e_run.py "e2e/e2e-ci-linux,e2e_l15/e2e-queue-linux"

What must hold (2026-12-22):
- every named script runs, and is reported by its job name; a red one never stops the ones after it;
- one red script makes this step, and so the run, red (exit 1), and the log names it: `FAILED-E2E [e2e / NAME]`;
- each script gets its own HOME and temp folder, and the checkout is put back as git has it after each one, so one
  script's leftovers cannot make the next pass or fail;
- a name that is not a packable job (ci_e2e.packable) is refused before anything runs (exit 2): a job with extra
  set-up keeps its own machine and is never run here half prepared.
No time limit is set here: a slow script is working, not dead; only the job's own backstop ends a machine.
"""
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_e2e  # noqa: E402

OWN = ("HOME", "USERPROFILE", "TMP", "TEMP", "TMPDIR", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
       "XDG_DATA_HOME", "XDG_STATE_HOME")


def resolve(names, jobs_of=ci_e2e.workflow_jobs, here=None):
    """-> ([(label, command, check)], [refusals]). label = WORKFLOW/JOB as planned; check = the name the job's own
    check run has when it runs alone ("e2e / NAME"), which is how a red script is named in the log."""
    here = here or ("windows-latest" if os.name == "nt" else "ubuntu-latest")
    found, refused = [], []
    for label in names:
        wf, _, name = label.partition("/")
        job = jobs_of(wf).get(name) if wf in ci_e2e.WORKFLOWS else None
        shape = ci_e2e.packable(name, job) if job else None
        if not shape:
            refused.append(f"{label}: not a packable e2e job (it keeps its own machine)")
        elif shape["os"] != here:
            refused.append(f"{label}: is a {shape['os']} job, this machine is {here}")
        else:
            found.append((label, shape["run"], f"{wf.replace('_', '-')} / {job.get('name') or name}"))
    return found, refused


#: a toolchain the machine installed under its real home: a script with a fresh HOME must still find it. Found by the
#: first whole run (51051233796): three Rust proofs were green alone and red packed, "rustup could not choose a version
#: of cargo to run ... no default is configured", because rustup looks for its settings in HOME/.rustup.
TOOLCHAINS = {"RUSTUP_HOME": ".rustup", "CARGO_HOME": ".cargo"}


def own_env(root, env=None):
    """A fresh HOME and temp folder under `root` for one script; every other variable as the machine has it, and the
    machine's own toolchain folders (TOOLCHAINS) named so that the fresh HOME does not hide them."""
    env = dict(os.environ if env is None else env)
    real = env.get("USERPROFILE") or env.get("HOME") or ""
    for key, folder in TOOLCHAINS.items():
        if real and not env.get(key):
            env[key] = str(Path(real) / folder)
    home, tmp = Path(root) / "home", Path(root) / "tmp"
    for d in (home, tmp, home / "AppData" / "Roaming", home / "AppData" / "Local"):
        d.mkdir(parents=True, exist_ok=True)
    for key in OWN:
        env.pop(key, None)
    env.update({"HOME": str(home), "TMP": str(tmp), "TEMP": str(tmp), "TMPDIR": str(tmp)})
    if os.name == "nt":
        env.update({"USERPROFILE": str(home), "APPDATA": str(home / "AppData" / "Roaming"),
                    "LOCALAPPDATA": str(home / "AppData" / "Local")})
    return env


def argv_of(command):
    """`python .github/e2e/x.py a b` -> [this interpreter, ...]: the pattern allows no shell word, so no shell is used."""
    words = shlex.split(command)
    return [sys.executable, *words[1:]]


def put_back(run=subprocess.run):
    """-> what the script left in the checkout (git's words), after putting tracked files back and removing new ones.
    Ignored files (the editable install's own folder, caches) stay: `git clean` runs without -x."""
    out = run(["git", "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True).stdout
    left = [line for line in out.splitlines() if line.strip()]
    if left:
        run(["git", "checkout", "--quiet", "--", "."], capture_output=True, text=True)
        run(["git", "clean", "-fdq"], capture_output=True, text=True)
    return left


PASS_FOR = ("auditbin_fetch.py",)     # owner, inbox 751: the only scripts that may see the job's GitHub pass (GH_TOKEN)


def pack_env(root, command, env=None):
    """own_env, and the job's GitHub pass only for a script named in PASS_FOR: every other script runs without it."""
    env = own_env(root, env)
    if not any(name in command for name in PASS_FOR):
        env.pop("GH_TOKEN", None)
    return env


def run_pack(jobs, root, call=subprocess.call, clock=time.monotonic, tidy=put_back, out=print):
    """-> [{job, rc, seconds, left}] for every job, in order; never stops at a red one."""
    rows = []
    for k, (label, command, check) in enumerate(jobs, 1):
        out(f"::group::e2e {label}: {command}")
        t0 = clock()
        try:
            rc = call(argv_of(command), env=pack_env(Path(root) / f"{k:02d}", command))
        except OSError as e:                      # the interpreter could not start it: red for this script, on to the next
            out(f"could not start: {e}")
            rc = 127
        seconds = clock() - t0
        out("::endgroup::")
        left = tidy()
        if left:
            out(f"::notice title=e2e {label} left files in the checkout::{'; '.join(left[:8])} (put back before the next script)")
        if rc:
            # read by fieldkit.method.strikes.failed_e2e (mainred, ci-wait, the keeper): the script by its own check name
            out(f"FAILED-E2E [{check}] exit {rc} after {seconds:.0f} s: {command}")
            out(f"::error title=e2e {label} failed::FAILED-E2E [{check}] exit {rc}: {command}")
        out(f"e2e {label}: {'PASS' if rc == 0 else 'FAIL'} (exit {rc}, {seconds:.0f} s)")
        rows.append({"job": label, "rc": rc, "seconds": round(seconds, 1), "left": left})
    return rows


def summary(rows):
    red = [r for r in rows if r["rc"]]
    lines = [f"e2e pack: {len(rows)} script(s), {len(rows) - len(red)} passed, {len(red)} failed", "",
             "| job | result | seconds |", "|---|---|---|"]
    lines += [f"| {r['job']} | {'PASS' if r['rc'] == 0 else 'FAIL exit ' + str(r['rc'])} | {r['seconds']:.0f} |" for r in rows]
    return "\n".join(lines)


def main(argv):
    names = [n for n in (argv[1] if len(argv) > 1 else "").split(",") if n]
    if not names:
        print("ci-e2e-run: no job named: give WORKFLOW/JOB,... (planned by .github/ci_e2e.py)")
        return 2
    jobs, refused = resolve(names)
    if refused:
        print("ci-e2e-run: REFUSED, nothing was run:\n  " + "\n  ".join(refused))
        return 2
    base = os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()
    rows = run_pack(jobs, tempfile.mkdtemp(prefix="e2e-pack-", dir=base))
    text = summary(rows)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")
    return 1 if any(r["rc"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
