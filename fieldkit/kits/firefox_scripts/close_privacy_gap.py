"""Land the Column A close-list prefs that only ever existed in a user.js.

THE GAP
  patches/14.EGRESS.LOCKDOWN's hardening plan defines a "Column A" of pure
  surveillance doors to close, and says to deploy them two ways:

      via 10.OVERRIDES/user.js  (runtime)
      AND 05.PREFS/firefox.js   (build default)

  Only the first happened. And a profile-level user.js is not deployed by any
  installer - on Windows nothing places it, and the audit on 2026-09-11 found
  no user.js in any profile on the build machine either. So five of the ten
  never reached a shipped build ON EITHER PLATFORM. That plan document is
  still headed "Status: PLAN (nothing changed yet)".

  Five, not four: browser.attribution.enabled was missed by the first pass of
  the audit because it was not in the list being checked. Reading the whole
  close-list file rather than the four already known is what found it - the
  same lesson as everything else here, which is that the check is only as good
  as the thing it thought to look at.

NOT A LEAK - DEFENCE IN DEPTH
  These are belts over transports that are already dead: the telemetry server
  is "", data submission is off and locked, and Glean never initialises
  because FOG.cpp returns before it. A 60-second socket capture on a clean
  profile reached none of the endpoints these prefs govern.

  So this closes a designed-but-unlanded layer, it does not stop an active
  leak. Worth doing precisely because the other layers could change.

WHY LOCKED
  Every pref already landed from this list is force+locked, because several of
  them are switched ON by a channel or build #ifdef branch in vanilla. An
  unlocked default can be flipped by that branch, by a policy, or by an
  add-on. Matching the existing convention.

USAGE
    python "working scripts/close_privacy_gap.py" --check
    python "working scripts/close_privacy_gap.py"
"""
import argparse
import io
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("GORILLA_ROOT")
            or Path(__file__).resolve().parent.parent)

TARGET = "browser/app/profile/firefox.js"
MARK = "GORILLA 2026-09-11: Column A close-list"

# (pref, value, why)
MISSING = [
    ("messaging-system.rsexperimentloader.enabled", "false",
     "Nimbus experiment loader"),
    ("browser.ping-centre.telemetry", "false",
     "Activity Stream ping-centre"),
    ("browser.newtabpage.activity-stream.feeds.telemetry", "false",
     "newtab feed telemetry"),
    ("toolkit.telemetry.coverage.opt-out", "true",
     "disables the coverage-ping mechanism (true is the OFF direction here)"),
    ("browser.attribution.enabled", "false",
     "install/attribution reporting"),
]

BLOCK = """
// -- %s ------------------------------
// These five were specified in patches/14.EGRESS.LOCKDOWN's Column A and
// deployed only to 10.OVERRIDES/user.js - a PROFILE file that no installer
// places. They never reached a shipped build on either platform.
//
// Belts over transports that are already dead (telemetry server "", data
// submission off and locked, Glean init skipped in FOG.cpp). Locked because
// vanilla switches several of this family ON via a channel/build #ifdef
// branch, and an unlocked default loses to that branch.
%s
"""


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    f = Path(args.root) / "src" / TARGET
    if not f.is_file():
        print("missing: %s" % f)
        return 1
    s = io.open(f, encoding="utf-8", newline="").read()

    if MARK in s:
        print("already applied - nothing to do")
        return 0

    todo = [(p, v, w) for p, v, w in MISSING
            if ('pref("%s"' % p) not in s]
    already = [p for p, _v, _w in MISSING if ('pref("%s"' % p) in s]

    for p in already:
        print("  already present : %s" % p)
    for p, v, w in todo:
        print("  will add        : %-52s %-6s  %s" % (p, v, w))

    if not todo:
        print("\nnothing to add")
        return 0
    if args.check:
        print("\ncheck mode - nothing written (%d would be added)" % len(todo))
        return 0

    lines = "\n".join('pref("%s", %s, locked);%s'
                      % (p, v, ("  // " + w) if w else "")
                      for p, v, w in todo)
    s = s.rstrip("\n") + "\n" + (BLOCK % (MARK, lines))
    io.open(f, "w", encoding="utf-8", newline="\n").write(s)
    print("\nadded %d pref(s) to %s" % (len(todo), TARGET))
    print("")
    print("NEXT - this file is baked into omni.ja, so it needs a rebuild:")
    print("    python harness/gorilla_build.py build")
    print("    python harness/gorilla_build.py package")
    print("    python \"working scripts/export_session_fixes.py\"")
    print("    python \"working scripts/audit_privacy_claims.py\"")
    return 0


if __name__ == "__main__":
    sys.exit(main())
