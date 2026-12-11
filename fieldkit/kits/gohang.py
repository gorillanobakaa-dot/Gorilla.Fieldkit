"""gohang: run `go test` one package at a time, each with a wall deadline, to find the package that hangs.

Usage: python -m fieldkit.kits.gohang REPO_DIR OUT_DIR [--deadline S]
Per package: go test -count=1 -v -timeout (deadline-30)s PKG, output to OUT_DIR/<n>.log. On wall expiry the whole
process tree is stopped (only the one this tool started) and the package is HANG. Summary line per package in OUT_DIR/summary.tsv.
"""
import argparse
import os
import signal
import subprocess
import sys
import time

from fieldkit import proc as fkproc


def stop_tree(p):
    """Stop the process this tool started, with its children."""
    if os.name == "nt":
        fkproc.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
    else:
        os.killpg(p.pid, signal.SIGKILL)          # its own session: see start_new_session
    p.wait()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("out")
    ap.add_argument("--deadline", type=int, default=240)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    pkgs = a.only or fkproc.run(["go", "list", "./..."], cwd=a.repo, capture_output=True, text=True,
                                    check=True).stdout.split()
    summary = open(os.path.join(a.out, "summary.tsv"), "a", encoding="utf-8")
    for i, pkg in enumerate(pkgs):
        log = os.path.join(a.out, "%02d.log" % i)
        t0 = time.time()
        with open(log, "wb") as f:
            p = fkproc.Popen(["go", "test", "-count=1", "-v", "-timeout", "%ds" % (a.deadline - 30), pkg],
                                 cwd=a.repo, stdout=f, stderr=subprocess.STDOUT, start_new_session=os.name != "nt")
            try:
                rc = p.wait(timeout=a.deadline)
                verdict = "PASS" if rc == 0 else "FAIL"
            except subprocess.TimeoutExpired:
                stop_tree(p)
                rc, verdict = None, "HANG"
        line = "%s\t%.1f\t%s\t%s\t%s" % (verdict, time.time() - t0, rc, pkg, log)
        print(line, flush=True)
        summary.write(line + "\n")
        summary.flush()


if __name__ == "__main__":
    sys.exit(main())
