# Version: 1.0.0 · updated 26-12-17
"""fieldkit mac default-browser / retire-app: make one installed browser the default on an old Mac, and move an
old app out of the way without deleting it.

2026-12-17 (P54): on the MacBook Air (macOS 10.13) every Google sign-in opened the old Safari, which can no longer
use the web. http and https pointed at the bundle id org.mozilla.firefox, which was no longer installed; the browser
that is, Gorilla Unleashed (org.mozilla.gorilla.unleashed), was never asked, so macOS fell back to Safari.

Windows: the default browser cannot be set in code (the UserChoice hash), so only the Settings page is printed."""
import base64
import json
import re
import shlex
import sys
import time

from fieldkit import proc as fkproc

TRASH_DIR = "Agents.Work.Trash-user"            # in the Mac user's home; nothing here is ever deleted
SCHEMES = ("http", "https")
TYPES = ("public.html", "public.xhtml", "public.url")
WINDOWS_PAGE = "ms-settings:defaultapps"
BUNDLE_RE = re.compile(r"^[A-Za-z0-9.\-]+$")
APP_RE = re.compile(r"^[^/\x00']+\.app$")

# Runs ON the Mac (macOS 10.13 python 2.7 or 3): point http, https, html, xhtml and url at one bundle id.
SET_SCRIPT = '''import os, sys, shutil, subprocess, time
import plistlib
BID = sys.argv[1]
p = os.path.expanduser("~/Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist")
bak = p + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
shutil.copy2(p, bak)
subprocess.check_call(["plutil", "-convert", "xml1", "-o", "/tmp/ls.xml", p])
d = plistlib.readPlist("/tmp/ls.xml") if hasattr(plistlib, "readPlist") else plistlib.load(open("/tmp/ls.xml", "rb"))
hs = d.get("LSHandlers", [])
schemes = ("http", "https")
types = ("public.html", "public.xhtml", "public.url")
keep = [h for h in hs if h.get("LSHandlerURLScheme") not in schemes and h.get("LSHandlerContentType") not in types]
for s in schemes:
    keep.append({"LSHandlerURLScheme": s, "LSHandlerRoleAll": BID, "LSHandlerPreferredVersions": {"LSHandlerRoleAll": "-"}})
for t in types:
    keep.append({"LSHandlerContentType": t, "LSHandlerRoleAll": BID, "LSHandlerPreferredVersions": {"LSHandlerRoleAll": "-"}})
d["LSHandlers"] = keep
if hasattr(plistlib, "writePlist"):
    plistlib.writePlist(d, "/tmp/ls.xml")
else:
    plistlib.dump(d, open("/tmp/ls.xml", "wb"))
subprocess.check_call(["plutil", "-convert", "binary1", "-o", p, "/tmp/ls.xml"])
subprocess.call(["killall", "lsd"])
print("backup " + bak)
print("set http https html xhtml url -> " + BID)
'''

# Runs ON the Mac: handlers (scheme or type) whose bundle id has no app. Prints DANGLING lines, then OK.
DOCTOR_SCRIPT = '''import os, subprocess, plistlib
p = os.path.expanduser("~/Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist")
subprocess.check_call(["plutil", "-convert", "xml1", "-o", "/tmp/ls-doctor.xml", p])
d = plistlib.readPlist("/tmp/ls-doctor.xml") if hasattr(plistlib, "readPlist") else plistlib.load(open("/tmp/ls-doctor.xml", "rb"))
js = 'ObjC.import("AppKit"); $.NSWorkspace.sharedWorkspace.URLForApplicationWithBundleIdentifier("%s").path'
seen = set()
for h in d.get("LSHandlers", []):
    key = h.get("LSHandlerURLScheme") or h.get("LSHandlerContentType")
    bid = h.get("LSHandlerRoleAll")
    if key not in ("http", "https", "public.html") or not bid or bid == "-" or bid in seen:
        continue
    seen.add(bid)
    r = subprocess.Popen(["osascript", "-l", "JavaScript", "-e", js % bid], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out = r.communicate()[0].decode("utf-8", "replace").strip()
    if r.returncode != 0 or not out or out == "null":
        print("DANGLING %s %s" % (key, bid))
print("OK")
'''


def _run(argv, runner=None, timeout=60):
    if runner:
        return runner(argv)
    try:
        r = fkproc.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except FileNotFoundError:
        return 127, f"{argv[0]}: not installed"


def _py_line(script, *args):
    """A shell line that runs a Python script on the Mac without a file or stdin: base64 through the line."""
    b64 = base64.b64encode(script.encode()).decode()
    return f"echo {b64} | base64 -D | python - " + " ".join(shlex.quote(a) for a in args)


def verify_js(url="https://accounts.google.com"):
    return ("ObjC.import('AppKit'); $.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL("
            f"$.NSURL.URLWithString('{url}')).path")


def find_app(ssh, apps_dir="/Applications"):
    """The Gorilla browser in /Applications: (app path, bundle id) or (None, why). ssh(line) -> (rc, text)."""
    rc, out = ssh(f"ls -d {apps_dir}/Gorilla*.app 2>/dev/null")
    apps = [x for x in out.splitlines() if x.endswith(".app")]
    if rc != 0 or not apps:
        return None, f"no Gorilla*.app in {apps_dir}; name the app: fieldkit mac default-browser HOST APP"
    if len(apps) > 1:
        return None, "several apps found, name one: " + ", ".join(apps)
    return apps[0], None


def bundle_id(ssh, app):
    rc, out = ssh(f"defaults read {shlex.quote(app + '/Contents/Info')} CFBundleIdentifier")
    out = out.strip()
    if rc != 0 or not BUNDLE_RE.match(out):
        return None, f"cannot read the bundle id of {app}: {out[-120:]}"
    return out, None


def default_browser_mac(ssh, app=None, plan=False, out=print):
    """Back up, set, killall lsd, verify. ssh(line) -> (rc, text). Returns 0 verified, 1 not."""
    if app is None:
        app, why = find_app(ssh)
        if not app:
            out(f"REFUSED: {why}")
            return 2
    elif not app.startswith("/"):
        app = f"/Applications/{app if app.endswith('.app') else app + '.app'}"
    bid, why = bundle_id(ssh, app)
    if not bid:
        out(f"REFUSED: {why}")
        return 2
    line = _py_line(SET_SCRIPT, bid)
    verify = f"osascript -l JavaScript -e {shlex.quote(verify_js())}"
    if plan:
        out(f"PLAN: set http, https, public.html, public.xhtml, public.url -> {bid} ({app})")
        out("  1. back up com.apple.launchservices.secure.plist (kept beside it as .bak-TIME)")
        out("  2. rewrite the five handlers  3. killall lsd  4. verify:")
        out(f"  {verify}")
        return 0
    rc, text = ssh(line)
    out(text)
    if rc != 0:
        out(f"FAILED to set the handlers (exit {rc}); the backup, if made, is the .bak-TIME file next to the plist")
        return 1
    time.sleep(2)                                    # lsd restarts
    rc, got = ssh(verify)
    got = got.strip()
    if rc == 0 and got == app:
        out(f"VERIFIED: https://accounts.google.com opens {got}")
        return 0
    out(f"NOT VERIFIED: https opens {got or '(nothing)'}, wanted {app}. Log out and in, or restart the Mac, then run again.")
    return 1


def default_browser_local(app, system=None, runner=None, out=print, plan=False):
    """This computer. Linux: xdg-settings. Windows: only the Settings page, because the UserChoice hash blocks code."""
    system = system or sys.platform
    if system.startswith("win"):
        out("Windows cannot be set in code: the UserChoice hash is checked by Windows itself.")
        out(f"Open this page and choose the browser by hand: {WINDOWS_PAGE}")
        out("NOT VERIFIED: nothing was changed.")
        return 3
    if system.startswith("linux"):
        if not app:
            out("REFUSED: name the .desktop file, e.g. gorilla-unleashed.desktop")
            return 2
        desk = app if app.endswith(".desktop") else app + ".desktop"
        if plan:
            out(f"PLAN: xdg-settings set default-web-browser {desk}; xdg-settings get default-web-browser")
            return 0
        rc, text = _run(["xdg-settings", "set", "default-web-browser", desk], runner)
        if rc != 0:
            out(f"FAILED: {text}")
            return 1
        rc, got = _run(["xdg-settings", "get", "default-web-browser"], runner)
        if got.strip() == desk:
            out(f"VERIFIED: default-web-browser is {got.strip()}")
            return 0
        out(f"NOT VERIFIED: xdg-settings says {got.strip()!r}")
        return 1
    out(f"REFUSED: this system ({system}) is reached with a Mac name: fieldkit mac default-browser HOST")
    return 2


def doctor_rows(ssh):
    """[(ok, line)]: handlers that name an app no longer installed (the 2026-12-17 Safari fallback)."""
    rc, text = ssh(_py_line(DOCTOR_SCRIPT))
    if rc != 0 or "OK" not in text.splitlines()[-1:]:
        return [(True, f"note: default-browser check did not run ({text[-100:] or rc})")]
    bad = [l.split() for l in text.splitlines() if l.startswith("DANGLING")]
    if not bad:
        return [(True, "default browser handlers: every app named is installed")]
    return [(False, f"{key} opens {bid}, which is not installed, so macOS falls back to Safari: "
                    "fieldkit mac default-browser NAME") for _, key, bid in bad]


def retire_app(ssh, name, app, plan=False, out=print, inbox=None, now=None):
    """Move the app to ~/Agents.Work.Trash-user/STAMP/ with a manifest. Never deletes. No sudo: print the
    one ssh -t line and add it to the inbox. Returns 0 moved, 3 owner step needed, 2 refused."""
    base = app if app.endswith(".app") else app + ".app"
    if not APP_RE.match(base):
        out(f"REFUSED: {app!r} is not an app name like Safari.app")
        return 2
    path = f"/Applications/{base}"
    stamp = now or time.strftime("%Y%m%d-%H%M%S")
    dest = f"{TRASH_DIR}/{stamp}"
    manifest = json.dumps({"app": path, "moved_to": f"~/{dest}/{base}", "when": stamp,
                           "restore": f"sudo mv ~/{dest}/{base} /Applications/"})
    mv = (f"mkdir -p ~/{dest} && printf %s {shlex.quote(manifest)} > ~/{dest}/MANIFEST.json && "
          f"test -d {shlex.quote(path)} && mv {shlex.quote(path)} ~/{dest}/")
    sudo = f"sudo sh -c {shlex.quote(mv)}"
    restore = f"ssh -t {name} 'sudo mv ~/{dest}/{base} /Applications/'"
    if plan:
        out(f"PLAN: move {path} to ~/{dest}/ with MANIFEST.json (nothing deleted)")
        out(f"  restore: {restore}")
        return 0
    rc, text = ssh(f"test -d {shlex.quote(path)} && echo PRESENT")
    if "PRESENT" not in text:
        out(f"NOTHING TO DO: {path} is not on the Mac")
        return 0
    rc, text = ssh(mv)
    if rc != 0:
        rc, text = ssh(f"sudo -n true 2>/dev/null && {sudo}")      # passwordless sudo, if the Mac has it
    if rc == 0:
        _, here = ssh(f"test -d ~/{dest}/{base} && echo THERE; test -d {shlex.quote(path)} && echo STILL")
        if "THERE" in here and "STILL" not in here:
            out(f"MOVED (verified): {path} -> ~/{dest}/{base}")
            out(f"RESTORE: {restore}")
            return 0
    owner = f"ssh -t {name} {shlex.quote(sudo)}"
    out(f"OWNER STEP: {path} needs sudo, and sudo needs the Mac password. Run this one line:")
    out(f"  {owner}")
    out(f"RESTORE: {restore}")
    (inbox or _inbox)(f"Retire {base} on the Mac {name}", f"{base} cannot use the web and needs sudo to move; "
                      "it is moved to Trash, never deleted", owner)
    return 3


def _inbox(title, why, command):
    rc, text = _run([sys.executable, "-m", "fieldkit", "inbox", "add", title, why, command, "--kind", "hardline"])
    print("inbox: " + ("added" if rc == 0 else f"NOT added ({text[-100:]})"))
