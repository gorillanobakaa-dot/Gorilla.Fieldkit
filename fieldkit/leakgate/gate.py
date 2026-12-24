"""The release gate: scenarios x sensors -> events -> fail-closed policies -> the owner's machine-readable result.

A policy PASSes only when (a) every event it judges is matched by an APPROVED allowlist entry (or is required by
the test definition itself, e.g. the real page's own host), and (b) every sensor the policy requires actually
collected. A release run (--release) requires the packet sensor (elevated shell) and 3 repetitions.

On this Windows laptop the environment is not the spec's disposable VM: other programs resolve names and open
sockets too. Wire DNS that no browser sensor saw is reported as `unattributed`; it fails only when it names a
vendor or tracker domain. The Linux network-namespace runner (linux.py) is the authoritative environment.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from . import allow as al, audit, restart, scenarios as sc, sensors as se
from ..buildh.proof import VENDOR_HOST, AD_HOSTS
from fieldkit.core.settings import load_yaml

TELEMETRY_HOSTS = ("incoming.telemetry.mozilla.org", "*.telemetry.mozilla.org", "telemetry*.mozilla.org", "*glean*",  # telemetry-ok: block list: hosts the leak gate fails on
                   "crash-reports.mozilla.com", "crash-stats.mozilla.org", "*.crash-reports.mozilla.com")  # telemetry-ok: block list: hosts the leak gate fails on
EXPERIMENT_HOSTS = ("normandy*.mozilla.org", "normandy.cdn.mozilla.net", "*experimenter*", "*nimbus*")
REMOTE_SETTINGS_HOSTS = ("firefox.settings.services.mozilla.com", "firefox-settings-attachments.cdn.mozilla.net",  # telemetry-ok: a name in a block list, a host the leak gate blocks, or a test fixture; no telemetry is sent
                         "content-signature-2.cdn.mozilla.net", "*.settings.services.mozilla.com")
UPDATE_HOSTS = ("aus5.mozilla.org", "aus*.mozilla.org", "download.mozilla.org", "*.cdn.mozilla.net", "archive.mozilla.org",
                "versioncheck*.addons.mozilla.org")
TELEMETRY_FILES = ("datareporting/*", "saved-telemetry-pings/*", "crashes/*", "minidumps/*", "ExperimentStoreData.json",
                   "shield-preference-experiments.json", "storage/permanent/chrome/idb/*remote-settings*",
                   "*pending_pings*", "*glean*",
                   # Linux paths are absolute (~/.mozilla/firefox/Crash Reports/...); only ever adds findings
                   "*/Crash Reports/*", "*/datareporting/*", "*/saved-telemetry-pings/*", "*/minidumps/*", "*.dmp")
POLICIES = ("NETWORK_POLICY", "TELEMETRY_POLICY", "DNS_POLICY", "PROCESS_POLICY", "FILESYSTEM_POLICY", "SOCKET_POLICY",
            "WEBRTC_POLICY", "LAN_POLICY", "PROXY_POLICY", "IPV6_POLICY", "CANARY_POLICY", "SHUTDOWN_POLICY", "REPRODUCIBILITY_POLICY",
            "SOURCE_POLICY", "BINARY_POLICY", "DEPENDENCY_POLICY", "TLS_POLICY", "REGRESSION_POLICY", "ALLOWLIST_POLICY")


def _fn(host, globs):
    import fnmatch
    return any(fnmatch.fnmatch(host, g) for g in globs)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _cmd(args):
    try:
        return fkproc.run(args, capture_output=True, text=True, timeout=60).stdout.strip().splitlines()[0]
    except Exception as e:
        return f"unavailable ({type(e).__name__})"


def build_manifest(copy_dir, workdir_tree, upstream, allow_path, spec_path):
    import configparser
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(Path(copy_dir) / "application.ini", encoding="utf-8")
    pl = configparser.ConfigParser(interpolation=None)
    pl.read(Path(copy_dir) / "platform.ini", encoding="utf-8")
    clang = Path.home() / ".mozbuild" / "clang" / "bin" / "clang-cl.exe"
    fk = Path(__file__).resolve().parents[2]
    return {
        "BUILD": cp.get("App", "BuildID", fallback=None), "VERSION": cp.get("App", "Version", fallback=None),
        "SOURCE": {"tree_head": _cmd(["git", "-C", str(workdir_tree), "rev-parse", "HEAD"]), "upstream": upstream,
                   "platform_source_stamp": pl.get("Build", "SourceStamp", fallback=None)},
        "BINARY_SHA256": {n: _sha(Path(copy_dir) / n) for n in ("firefox.exe", "xul.dll", "firefox", "libxul.so", "omni.ja", "browser/omni.ja") if (Path(copy_dir) / n).is_file()},
        "OS": platform.platform(), "KERNEL": platform.version(), "ARCHITECTURE": platform.machine(),
        "TOOLCHAIN": {"clang-cl": _cmd([str(clang), "--version"]) if clang.is_file() else "not found", "rustc": _cmd(["rustc", "--version"]),
                      "python": sys.version.split()[0]},
        "HARNESS_VERSION": _cmd(["git", "-C", str(fk), "rev-parse", "HEAD"]),
        "ALLOWLIST_SHA256": _sha(allow_path) if Path(allow_path).is_file() else None,
        "SPEC_SHA256": _sha(spec_path) if Path(spec_path).is_file() else None,
        "CONFIGURE": configure_record(),
        "PROFILE_CONFIGURATION": "fresh throwaway profile per scenario and mode; user.js: no default-browser check, no about:welcome, downloads into the profile",
        "NETWORK_CONFIGURATION": ("Linux network namespace behind nftables (output policy DROP); direct and mitmproxy-pinned runs"
                                  if sys.platform.startswith("linux") else
                                  "Windows host network (NOT the spec's namespace); direct and mitmproxy-pinned runs"),
    }


def configure_record(objdir=Path("C:/gfobj"), mozconfig=Path.home() / "Documents" / "Gorilla.firefox" / "config" / "mozconfig.win64"):
    """Configure arguments (the mozconfig ac_add_options) and the MOZ_* substitutions configure produced."""
    out = {"mozconfig": None, "MOZ": {}}
    if Path(mozconfig).is_file():
        out["mozconfig"] = [l.strip() for l in Path(mozconfig).read_text(encoding="utf-8", errors="replace").splitlines()
                            if l.strip().startswith(("ac_add_options", "mk_add_options", "export "))]
    cs = Path(objdir) / "config.status"
    if cs.is_file():
        import re as _re
        for m in _re.finditer(r"'(MOZ_[A-Z0-9_]+)':\s*'([^']*)'", cs.read_text(encoding="utf-8", errors="replace")):
            out["MOZ"][m.group(1)] = m.group(2)
    return out


def stop_started(p, wait=10):
    """Stop a process THIS gate started, by its PID (with its children on Windows); nothing else is touched.
    The Linux runner terminates its own child and kills it if it lingers."""
    if p.poll() is not None:
        return
    if sys.platform == "win32":
        fkproc.kill_tree(p.pid)
        return
    p.terminate()
    try:
        p.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait(timeout=wait)


def ensure_ca(work):
    conf = Path(work) / "mitm-conf"
    conf.mkdir(parents=True, exist_ok=True)
    ca = conf / "mitmproxy-ca-cert.pem"
    if not ca.exists():
        mitmdump = shutil.which("mitmdump") or str(Path(sys.executable).parent / "Scripts" / "mitmdump.exe" if sys.platform == "win32"
                                                   else Path(sys.executable).parent / "mitmdump")
        p = fkproc.Popen([mitmdump, "--listen-port", str(se.free_port()), "--set", f"confdir={conf}", "-q"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.time()
        while not ca.exists() and p.poll() is None and time.time() - t0 < 600:      # an old disk starts it slowly
            time.sleep(0.5)
        stop_started(p)
        if not ca.exists():
            raise RuntimeError(f"mitmdump wrote no certificate into {conf}: start it once by hand to see why")
    return ca


# ---------------------------------------------------------------------------------------------- judging
def judge(events, allow, scenario_hosts, copy_dirs, server_results, repeat, packets, quick):
    """-> (policies {name: {"result", "why", "unexpected": [...]}} , lists for the result)."""
    resolved = {}
    names_by_scenario = {}
    for e in events:
        if e["kind"] in ("dest", "dns", "sni"):
            names_by_scenario.setdefault(e["scenario"], set()).add(e["value"])
    # 2026-10-19: no live lookup at judging time. Resolving every observed name here sent real DNS queries (the
    # canary's planted incoming.telemetry.mozilla.org, eight times during the 158 build 2 gate) and made the verdict  telemetry-ok: names it to explain a rule
    # depend on what the network answered later. Addresses come only from the run's own evidence: the wire's DNS
    # answers and the build's resolver log (dns-a events, below).

    def allowed(kind, value, scen, port=None):
        # the scenario's own destinations hold for every witness, the packet capture's DNS too (2026-10-04: the
        # "page" scenario's www.anthropic.com was FAIL as dns-wire while allowed as dns)
        # the DoH witness of dns-controlled mode records under the pseudo-scenario "(dns-controlled)": a host any
        # scenario defines is the test's own (2026-10-04: www.anthropic.com of the "page" scenario was flagged)
        own = scenario_hosts.get(scen, []) if not str(scen).startswith("(") else [h for hs in scenario_hosts.values() for h in hs]
        if kind in ("dest", "dns", "sni", "dns-wire") and _fn(value, own):
            return "allowed", "test-definition"
        k = {"sni": "dest", "dns-wire": "dns"}.get(kind, kind)
        return al.verdict(allow, k, value, scen, port)

    # the DNS witness ran in a window when it recorded at least one lookup there; the UDP ports build processes held
    witness_ran = {}
    build_udp_ports = set()
    for e in events:
        if e["kind"] == "dns-attribution":
            witness_ran[(e["scenario"], e["mode"], e.get("rep"))] = True
        elif e["kind"] == "udp":
            m = re.search(r":(\d+)$", str(e.get("value", "")))
            if m:
                build_udp_ports.add(int(m.group(1)))
    # alias -> names it was the CNAME target of, per scenario, read from DNS answers on the wire
    aliases = {}
    for e in events:
        if e["kind"] == "dns-cname":
            aliases.setdefault((e["scenario"], e["target"].rstrip(".")), set()).add(e["value"].rstrip("."))

    def cname_of_allowed(host, scen, depth=0):
        for parent in aliases.get((scen, host), ()):
            if allowed("dns", parent, scen)[0] == "allowed" or (depth < 6 and cname_of_allowed(parent, scen, depth + 1)):
                return True
        return False

    for e in events:                # addresses the wire's own DNS answers gave to names allowed in that scenario
        if e["kind"] == "dns-a":
            name = e["value"].rstrip(".")
            if allowed("dns", name, e["scenario"])[0] == "allowed" or cname_of_allowed(name, e["scenario"]):
                resolved.setdefault(e["scenario"], set()).add(e["ip"])

    # 2026-10-06 (build 27 run 20261005-200543). Windows' DNS client answers a repeated name from its cache, so a scene
    # can use an address whose answer crossed the wire only in an EARLIER scene: uBlock Origin's list download to
    # cdn.jsdelivr.net (104.17.208.5, over QUIC) failed WEBRTC_POLICY although the browser had asked for that very
    # name in the scene. The names the BUILD asked in a scene (its own sensors, or the DNS witness naming a build
    # process) get every address the wire gave those names anywhere in the run, when the name is allowed there.
    answers, alias_parents = {}, {}
    for e in events:
        if e["kind"] == "dns-a":
            answers.setdefault(e["value"].rstrip("."), set()).add(e["ip"])
        elif e["kind"] == "dns-cname":
            alias_parents.setdefault(e["target"].rstrip("."), set()).add(e["value"].rstrip("."))

    def allowed_here(name, scen, depth=0):
        if allowed("dns", name, scen)[0] == "allowed":
            return True
        return depth < 6 and any(allowed_here(pn, scen, depth + 1) for pn in alias_parents.get(name, ()))

    def window(e):
        return (e["scenario"], e["mode"], e.get("rep"))
    asked_by_build, asked_by_other = {}, {}
    for e in events:
        if e["kind"] == "dns-attribution":
            (asked_by_build if e.get("in_build") else asked_by_other).setdefault(window(e), set()).add(e["value"].rstrip("."))
        elif e["kind"] in ("dest", "dns", "sni") and canon(e.get("sensor")) not in ("pktmon", "doh-server"):
            asked_by_build.setdefault(window(e), set()).add(str(e["value"]).rstrip("."))
    # owner 2026-10-19 (proposal F): the controlled resolver serves only the build copies, so every name it was asked
    # was asked BY THE BUILD in each dns-controlled window of the run (its log is kept under "(dns-controlled)", not
    # under the scenario; 2026-10-19 newtab re-run: uBlock's malware-filter.gitlab.io list failed NETWORK and IPV6)
    doh_names = {str(e["value"]).rstrip(".") for e in events if e.get("sensor") == "doh-server" and e["kind"] == "dns"}
    if doh_names:
        for w in {window(e) for e in events if e.get("mode") == "dns-controlled" and not str(e["scenario"]).startswith("(")}:
            asked_by_build.setdefault(w, set()).update(doh_names)
    for (scen, _mode, _rep), names in asked_by_build.items():
        for n in names:
            if n in answers and allowed_here(n, scen):
                resolved.setdefault(scen, set()).update(answers[n])
    # this machine's own addresses: the source of its DNS queries on the wire
    machine_ips = set()
    for e in events:
        if e["kind"] == "dns-wire":
            m = re.search(r"from (\S+):\d+$", e.get("detail", ""))
            if m and se.lan_address(m.group(1)):
                machine_ips.add(m.group(1))
    # owner 2026-10-19 (proposal B): DNS may leave from a link-local address while sockets use a rotating temporary
    # IPv6 address. Also this machine's: its interface addresses (machine-ip, recorded per window), and the local
    # address of any socket a sampled process bound (no process can bind an address its machine does not own)
    for e in events:
        if e["kind"] == "machine-ip":
            machine_ips.add(str(e["value"]))
        elif e["kind"] in ("udp", "listener") and e.get("sensor") == "sockets":
            ip = str(e["value"]).rsplit(":", 1)[0].strip("[]")
            if ip not in ("0.0.0.0", "::", "127.0.0.1", "::1", "*") and not ip.startswith("127."):
                machine_ips.add(ip)

    lists = {k: [] for k in ("UNEXPECTED_DESTINATIONS", "UNEXPECTED_DNS", "UNEXPECTED_PROCESSES", "UNEXPECTED_EXECUTABLES",
                             "UNEXPECTED_FILES", "UNEXPECTED_SOCKETS", "UNEXPECTED_TELEMETRY", "UNEXPECTED_EXPERIMENTS",
                             "UNEXPECTED_REMOTE_SETTINGS", "UNEXPECTED_UPDATES", "UNEXPECTED_CANARIES", "UNATTRIBUTED_WIRE_DNS", "OTHER_PROGRAMS",
                             "PENDING_APPROVAL")}
    fail = {p: [] for p in POLICIES}
    # a `coverage` event says a sensor ran in one scenario (gate.action_checks); it is not an observation
    sensors_seen = {canon(e["sensor"]) for e in events if e["kind"] != "coverage"}

    def note(policy, listname, e, why):
        item = f"[{e['scenario']}/{e['mode']}/{e['sensor']}] {e['kind']} {e['value']}" + (f":{e['port']}" if e.get("port") else "") + f" - {why}"
        fail[policy].append(item)
        if listname:
            lists[listname].append(item)

    copy_prefixes = [str(Path(c)).lower() for c in copy_dirs]

    def socket_in_build(e):
        if e.get("sensor") != "sockets":
            return True
        if e.get("in_build") is False:
            return False
        exe = (e.get("exe") or "").lower()
        if exe and copy_prefixes and not any(exe.startswith(p) for p in copy_prefixes):
            return False
        chain = e.get("parent_chain") or []
        if chain and copy_prefixes:
            paths = [c.get("path", "").lower() for c in chain if c.get("path")]
            if paths and not any(any(p.startswith(cp) for cp in copy_prefixes) for p in paths):
                return False
        return True

    for e in events:
        k, v, scen = e["kind"], e["value"], e["scenario"]
        if not socket_in_build(e):
            lists["OTHER_PROGRAMS"].append(f"[{scen}/{e['mode']}/sockets] {k} {v}" + (f":{e['port']}" if e.get("port") else "")
                                           + f" ({e.get('detail', 'outside browser process tree')})")
            continue
        if k in ("dest", "sni", "dns", "dns-wire"):
            host = v.lower()
            if k == "dns-wire" and host not in names_by_scenario.get(scen, set()):
                who = [a for a in events if a["kind"] == "dns-attribution" and a["value"] == host
                       and a["scenario"] == scen and a["mode"] == e["mode"] and a.get("rep") == e.get("rep")]
                if who and not any(a.get("in_build") for a in who):
                    # the DNS witness names another program on this machine: not the browser, and never hidden
                    lists["OTHER_PROGRAMS"].append(f"[{scen}/{e['mode']}] {host} asked by "
                                                   + "; ".join(sorted({a['detail'].split(' ', 1)[1] for a in who})))
                    continue
            for globs, lname in ((TELEMETRY_HOSTS, "UNEXPECTED_TELEMETRY"), (EXPERIMENT_HOSTS, "UNEXPECTED_EXPERIMENTS"),
                                 (REMOTE_SETTINGS_HOSTS, "UNEXPECTED_REMOTE_SETTINGS"), (UPDATE_HOSTS, "UNEXPECTED_UPDATES")):
                if _fn(host, globs):
                    note("TELEMETRY_POLICY", lname, e, "telemetry/experiment/remote-settings/update host")
            if k in ("dest", "sni", "dns"):
                pol, lname = ("DNS_POLICY", "UNEXPECTED_DNS") if k == "dns" else ("NETWORK_POLICY", "UNEXPECTED_DESTINATIONS")
                for why in video_rule(host, scen):
                    note(pol, lname, e, why)
            if k == "dns-wire" and allowed(k, host, scen)[1] == "test-definition":
                continue
            if k == "dns-wire" and cname_of_allowed(host, scen):
                continue                                  # the alias of a host that is itself allowed here
            if k == "dns-wire" and host not in names_by_scenario.get(scen, set()):
                who = [a for a in events if a["kind"] == "dns-attribution" and a["value"] == host
                       and a["scenario"] == scen and a["mode"] == e["mode"] and a.get("rep") == e.get("rep")]
                if who:
                    note("DNS_POLICY", "UNEXPECTED_DNS", e, "looked up BY THE BROWSER (DNS witness: " + who[0]["detail"] + ")")
                    continue
                m = re.search(r":(\d+)$", e.get("detail", ""))
                if witness_ran.get((scen, e["mode"], e.get("rep"))) and m and int(m.group(1)) not in build_udp_ports:
                    # The browser resolves through Windows' DNS client (TRR is locked off), and the witness records every
                    # such lookup with its PID. This query has no record and left from a UDP port no build process
                    # held: a program with its own resolver (Chromium-based apps send type 65 queries this way).
                    lists["OTHER_PROGRAMS"].append(f"[{scen}/{e['mode']}] {host} sent outside the Windows DNS client "
                                                   f"({e.get('detail', '')}): not a build process's socket")
                    continue
                if VENDOR_HOST.search(host) or any(host == a or host.endswith("." + a) for a in AD_HOSTS):
                    note("DNS_POLICY", "UNEXPECTED_DNS", e, "vendor/tracker name on the wire that no browser sensor saw (bypass?)")
                else:
                    lists["UNATTRIBUTED_WIRE_DNS"].append(host)
                continue
            verdict, eid = allowed(k, host, scen, e.get("port"))
            if verdict != "allowed":
                pol, lname = ("DNS_POLICY", "UNEXPECTED_DNS") if k in ("dns", "dns-wire") else ("NETWORK_POLICY", "UNEXPECTED_DESTINATIONS")
                note(pol, lname, e, verdict + (f" (entry {eid})" if eid else ""))
                if verdict == "pending":
                    lists["PENDING_APPROVAL"].append(eid)
        elif k == "dest-ip":
            if v in resolved.get(scen, set()):
                continue
            # A packet capture names no process: a port the browser once held can be reused by another program
            # later in the window (2026-10-06: a QUIC packet to 160.79.104.10, the address of claude.ai,
            # api.anthropic.com and www.anthropic.com, while only other programs had asked for those names in that
            # scene; a TCP packet to 57.144.63.32, WhatsApp's mmx-ds.cdn.whatsapp.net). When the wire's own answers
            # tie the address to names, the DNS witness ran in this window, the build asked none of those names here
            # and another program asked at least one, the packet is that program's.
            names = {n for n, ips in answers.items() if v in ips}
            if (names and witness_ran.get(window(e)) and not names & asked_by_build.get(window(e), set())
                    and names & asked_by_other.get(window(e), set())):
                lists["OTHER_PROGRAMS"].append(f"[{scen}/{e['mode']}] {v}:{e.get('port')} ({', '.join(sorted(names))}): "
                                               "asked for in this window by another program, never by the build")
                continue
            verdict, eid = al.verdict(allow, "ip", v, scen, e.get("port"))
            if verdict != "allowed":
                note("NETWORK_POLICY", "UNEXPECTED_DESTINATIONS", e, "an address no named destination resolves to (" + e.get("detail", "") + ")")
            if ":" in v and verdict != "allowed":
                note("IPV6_POLICY", None, e, "IPv6 destination")
            if scen == "webrtc":
                note("WEBRTC_POLICY", None, e, "the WebRTC page has no ICE servers: nothing may leave")
        elif k == "process":
            path = (e.get("detail") or "").lower()
            if not any(path.startswith(p) for p in copy_prefixes):
                note("PROCESS_POLICY", "UNEXPECTED_EXECUTABLES", e, f"executable outside the build: {e.get('detail')}")
            verdict, eid = al.verdict(allow, "process", v, scen)
            if verdict != "allowed":
                note("PROCESS_POLICY", "UNEXPECTED_PROCESSES", e, verdict)
        elif k == "process-after-shutdown":
            note("SHUTDOWN_POLICY", "UNEXPECTED_PROCESSES", e, "a build process alive after shutdown")
        elif k in ("listener", "udp"):
            verdict, eid = al.verdict(allow, k, v, scen)
            # this machine's own LAN address changes with the network (2026-10-06: the hotspot moved the laptop from
            # 172.22.82.96 to 10.169.253.96 and every WebRTC socket on it was "unexpected"); an allowlist entry
            # names it as <this-machine>
            ip = v.rsplit(":", 1)[0].strip("[]")
            if verdict != "allowed" and ip in machine_ips:
                verdict, eid = al.verdict(allow, k, "<this-machine>:" + v.rsplit(":", 1)[1], scen)
            if verdict != "allowed":
                note("SOCKET_POLICY", "UNEXPECTED_SOCKETS", e, verdict)
            if k == "listener" and not v.startswith(("127.", "[::1]", "::1")):
                note("SOCKET_POLICY", "UNEXPECTED_SOCKETS", e, "listener not bound to loopback")
        elif k in ("file", "file-system"):
            if _fn(v, TELEMETRY_FILES):
                note("TELEMETRY_POLICY", "UNEXPECTED_TELEMETRY", e, "telemetry/experiment/crash data on disk")
            verdict, eid = al.verdict(allow, k, v, scen)
            if verdict != "allowed":
                note("FILESYSTEM_POLICY", "UNEXPECTED_FILES", e, verdict)
        elif k == "foreign-packet":
            # a packet from a port another program held at that moment (sensors.PortOwners): named, not the browser's
            lists["OTHER_PROGRAMS"].append(f"[{scen}/{e['mode']}] {v}:{e.get('port')} {e.get('detail', '')}")
        elif k == "proxy-bypass":
            note("PROXY_POLICY", "UNEXPECTED_DESTINATIONS", e, "direct connection while a proxy was pinned")
        elif k == "canary":
            note("CANARY_POLICY", "UNEXPECTED_CANARIES", e, e.get("detail", ""))

    # WebRTC page result: no raw local IP in candidates
    for r in server_results:
        for c in (r.get("candidates") or []):
            parts = c.split()
            if len(parts) > 4 and not parts[4].endswith(".local") and (parts[4].startswith(("10.", "192.168.", "172.", "169.254.", "fe80"))):
                fail["WEBRTC_POLICY"].append(f"raw local address in an ICE candidate: {parts[4]}")

    # required sensors (fail closed: a policy nobody measured does not pass)
    need = {"NETWORK_POLICY": {"necko-http", "mitm", "sockets"} | ({"pktmon"} if packets else set()),
            "DNS_POLICY": {"necko-dns"} | ({"pktmon"} if packets else set()),
            "PROCESS_POLICY": {"process-tree"}, "FILESYSTEM_POLICY": {"filesystem"}, "SOCKET_POLICY": {"sockets"},
            "PROXY_POLICY": {"mitm", "sockets"}, "CANARY_POLICY": {"mitm", "necko-http"}, "TELEMETRY_POLICY": {"mitm", "necko-http", "filesystem"},
            "SHUTDOWN_POLICY": {"process-tree"}, "WEBRTC_POLICY": {"sockets"}, "IPV6_POLICY": {"sockets"}}
    for pol, sens in need.items():
        missing = sorted(s for s in sens if s not in sensors_seen)
        if missing:
            fail[pol].append(f"required sensor(s) did not collect: {shown(missing)}")
    if not packets:
        for pol in ("NETWORK_POLICY", "DNS_POLICY", "SHUTDOWN_POLICY", "WEBRTC_POLICY", "IPV6_POLICY"):
            fail[pol].append("packet-level sensor not run (needs an elevated shell): wire traffic unverified")
    if repeat < 3:
        fail["REPRODUCIBILITY_POLICY"].append(f"ran {repeat} time(s); the spec requires at least 3 identical runs")
    if quick:
        fail["SHUTDOWN_POLICY"].append("quick mode: idle and post-shutdown windows shorter than the release values")
    return fail, lists


def reproducibility(events, repeat, allow=None):
    """Host sets per scenario must be identical across repetitions. Hosts the maintainer approved for EVERY scenario
    (scenarios "*": the ad blocker's list updates) are left out: that traffic is background work on its own clock,
    so which run it lands in varies (2026-10-04, build 26: drm-request "differed" only by uBlock Origin list hosts).
    A host approved for one scenario only, or not approved, must still appear in every run or in none."""
    def background(e):
        if not allow:
            return False
        kind = "dns" if e["kind"] == "dns" else "dest"
        m = al.match(allow, kind, e["value"], e["scenario"], e.get("port"))
        return bool(m and m.get("approval") and m.get("scenarios", "*") == "*")
    by = {}
    for e in events:
        if e["kind"] in ("dest", "dns", "sni") and e["mode"] == "direct" and not background(e):
            by.setdefault((e["scenario"], e.get("rep", 0)), set()).add(e["value"])
    out = []
    for scen in {s for s, _ in by}:
        sets = [by.get((scen, r), set()) for r in range(repeat)]
        if any(s != sets[0] for s in sets[1:]):
            diff = set().union(*sets) - set.intersection(*sets)
            out.append(f"{scen}: host set differs between runs: {sorted(diff)[:8]}")
    return out


def video_rule(host, scen):
    """The video compromise (decision D-157-12), whatever the allowlist says: in a video scenario no Mozilla host, and a
    video plugin host (Widevine/OpenH264 makers) only in its own scenario. -> reasons to fail (empty = no objection;
    inside its own scenario a maker host still needs an approved, scenario-scoped allowlist entry)."""
    out = []
    if scen in sc.VIDEO_COMPROMISE and _fn(host, sc.MOZILLA_HOSTS):
        out.append(f"a Mozilla host in the video scenario {scen}: the video compromise never goes through Mozilla (D-157-12)")
    for own, globs in sc.VIDEO_COMPROMISE.items():
        if own != scen and _fn(host, globs):
            out.append(f"a video plugin host outside its scenario {own}: fetched only when a page needs it (D-157-12)")
    return out


#: sensor names that stand for a sensor class in the judge: tcpdump is the packet-level sensor on Linux, pktmon on
#: Windows. One vocabulary, one rule: the judge never asks which OS it ran on.
SENSOR_ALIASES = {"tcpdump": "pktmon"}


def canon(sensor):
    return SENSOR_ALIASES.get(sensor, sensor)


def sensors_required():
    """-> the per-OS sensor data (sensors_required.yaml)."""
    return load_yaml((Path(__file__).parent / "sensors_required.yaml").read_text(encoding="utf-8"))


def os_key():
    return "linux" if sys.platform.startswith("linux") else "windows"


def packet_sensor_name():
    """-> the packet sensor of THIS OS (tcpdump on Linux, pktmon on Windows), for messages."""
    return sensors_required()["packet_sensor"][os_key()]


def shown(names):
    """The sensor names of a failure message as this OS calls them (the judge's class `pktmon` is tcpdump on Linux)."""
    return [packet_sensor_name() if n == "pktmon" else n for n in names]


def required_coverage(mode, packets):
    """Sensors that must show they ran in every user-action scenario run (fail closed per scenario), on every OS."""
    need = {"process-tree", "filesystem", "sockets"}
    if mode == "direct":
        need |= {"necko-http", "necko-dns"} | ({"pktmon"} if packets else set())
    elif mode in ("proxied", "poisoned"):
        need |= {"mitm"}
    return need


def _lan_left(e, closed_ports):
    from . import sensors as _se
    v = str(e.get("value") or "")
    if not _se.lan_address(v):
        return False
    if v.startswith("127.") or v in ("::1", "[::1]"):
        return e.get("port") is not None and int(e["port"]) in closed_ports
    return True


def action_checks(ran, events, results, requests, packets):
    """Fail-closed checks of the user-action scenarios (scenarios.ACTION_SCENARIOS) that ran. -> (fail, lists):
    fail {"NETWORK_POLICY": [...], "LAN_POLICY": [...]}, lists {"LAN_REQUESTS_LEFT": [...]}.
      - every mode of every such scenario: each required sensor shows it ran (coverage or any event), else FAIL;
      - a page that must report (scenarios.REPORTING) never POSTed its result: the action never happened, FAIL;
      - a local path the scenario needs (scenarios.SERVED, e.g. the .exe) was never served, FAIL;
      - lan-probe: any socket/packet/necko evidence of a request to a private, link-local or the closed loopback
        address fails LAN_POLICY (the page is public by pref; a headless run has nobody to answer a permission
        prompt, so a request that left went without one), as does a fetch the page saw succeed."""
    fail = {"NETWORK_POLICY": [], "LAN_POLICY": []}
    lists = {"LAN_REQUESTS_LEFT": []}
    results = [r for r in results if isinstance(r, dict)]
    by = {}
    for e in events:
        by.setdefault((e.get("scenario"), e.get("mode")), set()).add(canon(e.get("sensor")))
    for scen in sc.ACTION_SCENARIOS:
        if scen not in ran:
            continue
        modes = sorted(m for (s_, m) in by if s_ == scen)
        if not modes:
            fail["NETWORK_POLICY"].append(f"[{scen}] no sensor collected anything: the scenario did not run")
        for m in modes:
            missing = sorted(required_coverage(m, packets) - by[(scen, m)])
            if missing:
                fail["NETWORK_POLICY"].append(f"[{scen}/{m}] sensor(s) collected nothing in this scenario: {shown(missing)}")
        if scen in sc.REPORTING and not any(r.get("scenario") == scen for r in results):
            fail["NETWORK_POLICY"].append(f"[{scen}] the page never reported: the user action was not exercised")
        for path in sc.SERVED.get(scen, ()):
            if not any(str(q.get("path", "")).split("?")[0] == path for q in requests):
                fail["NETWORK_POLICY"].append(f"[{scen}] the local server never served {path}: the user action was not exercised")
    if "lan-probe" in ran:
        reports = [r for r in results if r.get("scenario") == "lan-probe"]
        closed = {int(r["closed"]) for r in reports if str(r.get("closed", "")).isdigit()}
        if not reports:
            fail["LAN_POLICY"].append("the LAN probe page never reported")
        if not any(e.get("scenario") == "lan-probe" and e.get("sensor") in ("sockets", "strace", "pktmon", "tcpdump") for e in events):
            fail["LAN_POLICY"].append("no socket-level sensor collected in lan-probe: whether the requests left is unknown")
        for e in events:
            if e.get("scenario") == "lan-probe" and e.get("kind") in ("dest-ip", "dest-lan") and _lan_left(e, closed):
                item = f"[lan-probe/{e.get('mode')}/{e.get('sensor')}] {e['value']}:{e.get('port')}"
                lists["LAN_REQUESTS_LEFT"].append(item)
                fail["LAN_POLICY"].append(item + " - a public page reached the local network with no permission granted")
        for r in reports:
            for k, t in (r.get("targets") or {}).items():
                if isinstance(t, dict) and t.get("result") == "reached":
                    fail["LAN_POLICY"].append(f"[lan-probe] the page reached {t.get('url', k)}: Local Network Access did not stop it")
    return fail, lists


def source_messages(st):
    """SOURCE_POLICY failures from audit.static_audit: every inventoried file without an approved disposition fails;
    the ones with no disposition at all (newly inventoried) are named, so the maintainer can decide them."""
    out = []
    if st["unapproved"]:
        out.append(f"{len(st['unapproved'])} of {st['count']} network-capable source files have no approved disposition"
                   + (f"; {len(st['new_since_previous'])} new since release N-1" if st["new_since_previous"] else ""))
    und = st.get("undecided") or []
    if und:
        out.append(f"{len(und)} inventoried file(s) with no disposition at all (maintainer to decide): {und[:12]}")
    return out


def vendor_messages(bi):
    """BINARY_POLICY failures of the HOST INVENTORY: vendor https/wss hosts in omni.ja that nothing decided."""
    un = bi.get("vendor_unlisted") or []
    if not un:
        return []
    pend = set(bi.get("vendor_pending") or [])
    return [f"{len(un)} vendor host(s) in omni.ja with no approved disposition or allowlist entry"
            + (f" ({len(pend)} only pending)" if pend else "") + f": {un[:40]}"]


# ---------------------------------------------------------------------------------------------- run
PLAN_FILE = "gate-plan.json"
CHECKPOINT_DIR = "scenario-checkpoints"


def modes_for(name, quick):
    """The build copies a scenario runs on, in order: direct and proxied always, the controlled resolver for
    DNS_CONTROLLED, poisoned answers for POISONED in a release run; the graceful-shutdown scene on direct and proxied
    only."""
    if name in sc.GRACEFUL:
        return ["direct", "proxied"]
    modes = ["direct", "proxied"]
    if name in sc.DNS_CONTROLLED:
        modes.append("dns-controlled")
    if name in sc.POISONED and not quick:
        modes.append("poisoned")
    return modes


def planned_runs(repeat=1, quick=True, only=None):
    """Every scenario run a gate will start, as its profile names it ("<scenario>-r<rep>-<mode>"), in order."""
    return [f"{name}-r{rep}-{mode}" for name, *_ in sc.SCENARIOS if not only or name in only
            for rep in range(repeat) for mode in modes_for(name, quick)]


def previous_cargo_lock(n_minus_1_tree, workdir_tree=None):
    """Return the previous release's Cargo.lock text from n_minus_1_tree (git root commit if .git exists, else
    Cargo.lock on disk), falling back to a sibling release directory if n_minus_1_tree is not provided."""
    candidates = [Path(n_minus_1_tree)] if n_minus_1_tree else []
    if workdir_tree:
        candidates.append(Path(workdir_tree).parent / "155.0.1")
    for p in candidates:
        if not p or not p.is_dir():
            continue
        if (p / ".git").exists():
            r = fkproc.run(["git", "-C", str(p), "rev-list", "--max-parents=0", "HEAD"],
                               capture_output=True, text=True, timeout=30)
            root = r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""
            if root:
                r2 = fkproc.run(["git", "-C", str(p), "show", f"{root}:Cargo.lock"],
                                    capture_output=True, text=True, timeout=30)
                if r2.returncode == 0 and r2.stdout:
                    return r2.stdout
        if (p / "Cargo.lock").is_file():
            return (p / "Cargo.lock").read_text(encoding="utf-8")
    return None


def _write_partial(work, events, artifacts):
    """events.jsonl and artifacts.json as they stand; the final write replaces them. Never raises."""
    try:
        (work / "events.jsonl").write_text("\n".join(json.dumps(e, default=str) for e in events) + "\n", encoding="utf-8")
        (work / "artifacts.json").write_text(json.dumps(artifacts, indent=1, default=str), encoding="utf-8")
        (work / "partial.txt").write_text(f"partial: {len(artifacts)} runs done, the gate has not finished\n", encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _publish_json(path, data):
    """Publish a complete snapshot for readers while the gate is active."""
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    pending.replace(path)


def _scenario_checkpoint(folder, run_id, started, elapsed_s, events, artifact, streams, offsets):
    """Keep raw progress and sensor observations for diagnosis after an interruption."""
    positions = {name: len(rows) for name, rows in streams.items()}
    _publish_json(folder / f"{run_id}.json", {
        "scenario_run": run_id, "started_at": started, "elapsed_s": round(elapsed_s, 3),
        "events": events, "artifact": artifact,
        "observations_since_previous_checkpoint": {
            name: rows[offsets[name]:positions[name]] for name, rows in streams.items()
        },
    })
    return positions


def run(*args, say=print, **kw):
    """The gate under the one run guard (2026-10-26): observation and the safe reclaim only, before and during; it
    changes no allowlist, judgment or verdict. A STOP (free RAM under the floor after reclaiming) waits up to 10 min,
    then refuses the run with why; a broken guard is a warning and the gate runs."""
    import functools
    from ..core import preflight

    def refused(why):
        raise RuntimeError(f"leakgate: the preflight refused the run: {why}")
    measure = functools.partial(_run, *args, say=say, **kw)
    if not (sys.platform.startswith("linux") or sys.platform == "win32"):
        return preflight.call("leak gate", "gate", measure, say=say, wait_s=600, refused=refused)

    from .. import admission

    def measure_exclusively():
        # A machine has one test namespace or packet monitor.
        slot = admission.try_take(1, kind="leakgate", label="capture", root=Path.home() / ".fieldkit" / "leakgate")
        if slot is None:
            return refused("another gate owns local capture")
        try:
            return measure()
        finally:
            slot.release()

    return preflight.call("leak gate", "gate", measure_exclusively, say=say, wait_s=600, refused=refused)


def unpack_deb(deb, dest, runner=fkproc.run):
    """-> the folder of an unpacked .deb that holds the browser (the one with application.ini). No root, nothing installed."""
    r = runner(["dpkg-deb", "-x", str(deb), str(dest)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"leakgate: dpkg-deb could not unpack {Path(deb).name}: {(r.stderr or '').strip()[:200]}")
    ini = sorted(Path(dest).rglob("application.ini"), key=lambda q: len(q.parts))
    if not ini:
        raise RuntimeError(f"leakgate: no application.ini in {Path(deb).name}: not a browser package")
    return ini[0].parent


def _run(zip_path, owner_root, workdir_tree, upstream, workroot, repeat=1, quick=True, only=None, release=False,
         previous_zip=None, n_minus_1_tree=None, say=print, soak=None, firewall=False):
    owner_root = Path(owner_root)
    allow_path = al.path_for(owner_root)
    disp_path = owner_root / "leakgate" / "dispositions.json"
    spec_path = owner_root / "leakgate" / "SPEC.md"
    allow = al.load(allow_path)
    dispositions = json.loads(disp_path.read_text(encoding="utf-8")) if disp_path.is_file() else {}
    linux = sys.platform.startswith("linux")
    if linux:
        from . import linux as lx
        st0 = lx.selftest()
        if not st0["ok"]:
            raise RuntimeError(f"leakgate (linux): not root or missing required tools {st0['missing_required']}; see selftest")
    if release:
        repeat, quick = max(repeat, 3), False
    planned = planned_runs(repeat, quick, only)
    workroot = Path(workroot).resolve()                 # /proc reports absolute paths (P27)
    identity = None
    package_digest = None
    recovered = []
    work = workroot / time.strftime("%Y%m%d-%H%M%S")
    network = None
    if release and only is None and (linux or (sys.platform == "win32" and se.is_admin())):
        if not linux:
            network = restart.windows_network()
        package_digest = _sha(zip_path)
        identity = restart.context(package_digest, workdir_tree, upstream,
                                   (allow_path, spec_path, disp_path, owner_root / "leakgate" / "baseline.json",
                                    previous_zip), st0["tools"] if linux else restart.windows_tools(),
                                   {"work": os.environ.get("FIELDKIT_WORK_ID") or str(workroot),
                                    "scenarios": planned, "repeat": repeat, "soak": soak, "firewall": firewall}, _sha,
                                   network=network)
        if identity and workroot.is_dir():
            previous = next((path for path in sorted(workroot.iterdir(), reverse=True)
                             if path.is_dir() and re.fullmatch(r"\d{8}-\d{6}", path.name)), None)
            if previous:
                def recovered_cleanup(folder, recorded):
                    # The Windows identity already compared the baseline capture, DNS and firewall state.
                    return (not linux or lx.namespace_idle()) and restart.owner_gone(folder, recorded)

                recovered = restart.prefix(previous, planned, identity, CHECKPOINT_DIR, _sha,
                                           recovered_cleanup=recovered_cleanup)
                if recovered:
                    work = previous
                    say(f"  reusing {len(recovered)} verified scenario records from {previous.name}")
    work.mkdir(parents=True, exist_ok=bool(recovered))
    records = {row["scenario_run"]: receipt for row, receipt in recovered}
    run_owner = restart.owner() if identity else None

    def save_restart(state):
        _publish_json(work / restart.FILE, {"context": identity, "state": state, "owner": run_owner, "records": records})

    if identity:
        save_restart("running")
    if linux:
        packets, dns_prev = True, None
    else:
        # the elevated helper (one UAC click) only for a release run, which requires the packet sensor; a quick run
        # captures packets only when the shell is already elevated (2026-10-18: the overnight edit asked for UAC on
        # every run, the test suite included)
        packets = se.is_admin()
        if release and not packets:
            packets, _ = se.ensure_packet_sensor(work, say=say)
        dns_prev = se.dnsclient_enable() if se.is_admin() else None
    # quiet machine for the WHOLE run, Windows and Linux (owner 2026-10-18: "half a billion of them constantly pinging
    # all the UDP ports"): every user app that holds a network socket, or is on the quiet list, is stopped by PID now;
    # a holder judges every new process every 2 s and all of them every 30 s until this gate process ends. The
    # system, the gate, its browser and the watching agent are spared; a system daemon that talks is named, not
    # stopped. Logged in the run folder (quiet-start.json, quiet.log).
    try:
        from ..autopilot import quiet as _quiet
        talking = []
        stopped = _quiet.stop(_quiet.noisy(also=(os.getpid(),), talking_system=talking), say=say)
        holder = _quiet.start_holder(os.getpid(), work / "quiet.log")
        (work / "quiet-start.json").write_text(json.dumps({"stopped": stopped, "system_talking": talking,
                                                           "holder_pid": holder}, indent=1), encoding="utf-8")
        say(f"  quiet machine: {len(stopped)} app(s) stopped by PID; holder {holder} re-checks every 2 s; "
            f"{len(talking)} system process(es) talking, named in quiet-start.json")
    except Exception as e:  # noqa: BLE001 - a gate that cannot quiet the machine says so, it does not guess
        raise RuntimeError(f"leakgate: the machine could not be quieted ({e}); refusing to measure a noisy machine")
    is_deb = str(zip_path).endswith(".deb")
    zp = work / ("build.deb" if is_deb else "build.zip")
    shutil.copyfile(zip_path, zp)
    if identity and _sha(zp) != package_digest:
        raise RuntimeError("leakgate: the package changed between planning and copying")
    if linux:
        import tarfile
        def _tar_copy(dest, policies=None):
            dest = Path(dest)
            shutil.rmtree(dest, ignore_errors=True)
            dest.mkdir(parents=True)
            if is_deb:                                 # the Linux artifact: the .deb's install tree (dpkg-deb -x, no install)
                inner = unpack_deb(zp, dest / "_x")
            else:
                with tarfile.open(zp) as tf:
                    tf.extractall(dest / "_x")
                inner = next((dest / "_x").iterdir())
            for item in inner.iterdir():
                shutil.move(str(item), dest / item.name)
            shutil.rmtree(dest / "_x")
            if policies:
                (dest / "distribution").mkdir(exist_ok=True)
                (dest / "distribution" / "policies.json").write_text(json.dumps({"policies": policies}, indent=1), encoding="utf-8")
            return dest
        se.build_copy = lambda z, d, policies=None: _tar_copy(d, policies)
    direct = se.build_copy(zp, work / "build-direct")
    ca = ensure_ca(work)
    port = se.free_port()
    # Linux: the browser runs in a network namespace where 127.0.0.1 is its own; the gate's proxy, test server,
    # certificate pages and resolver listen on the veth's host side instead (linux.HOST_IP) and nft opens exactly them
    host = lx.HOST_IP if linux else "127.0.0.1"
    sport = se.free_port() if linux else None
    if linux:
        lx.netns_up(port, sport)                       # the veth host address exists only after this
        lx.snapshot_namespace(work)
    proxied = se.build_copy(zp, work / "build-proxied", {
        "Certificates": {"Install": [str(ca)]},
        "Proxy": {"Mode": "manual", "HTTPProxy": f"{host}:{port}", "UseHTTPProxyForAllProtocols": True, "Locked": True}})
    from . import extras
    approved_names = [v for e in allow.get("entries", []) if e.get("kind") in ("dns", "dest") and e.get("approval") for v in e.get("values", [])]
    doh = extras.DohServer(work, ca, approved_names + [h for s in sc.SCENARIOS for h in s[4]], bind=host)
    dnsctl = se.build_copy(zp, work / "build-dns", {
        "Certificates": {"Install": [str(ca)]},
        "DNSOverHTTPS": {"Enabled": True, "ProviderURL": doh.url(), "Locked": True, "Fallback": False}})
    certsrv = extras.CertServers(work, ca, bind=host)
    if linux:
        lx.allow_tcp_ports([doh.port, *certsrv.ports().values()])
    fw_name = None
    if firewall and linux:
        # the per-program outbound block is a Windows Firewall rule (PowerShell); on Linux the always-on equivalent is
        # the namespace's nftables output policy DROP (linux.netns_up), which blocks every run, not only this flag's
        say("  firewall: Linux - the namespace's nftables output policy DROP is always on (nothing but the gate's own servers is reachable); no PowerShell rule is made")
    elif firewall and packets:
        fw_name = f"leakgate-{work.name}"
        extras.firewall_block(str(direct / "firefox.exe"), fw_name)
        say(f"  firewall: outbound block for the direct build copy ({fw_name}); removed at the end")
    manifest = build_manifest(direct, workdir_tree, upstream, allow_path, spec_path)
    _publish_json(work / "build-manifest.json", manifest)
    say(f"leakgate: build {manifest['BUILD']} ({manifest['VERSION']}), packets {'ON' if packets else 'OFF (not elevated)'}, "
        f"repeat {repeat}, {'quick' if quick else 'release'} durations -> {work}")
    # the run's own record of what it will do, for `leakgate-status` while it runs (2026-10-06: the hourly sitrep of a
    # 4-hour release run had the run folder, the gate's PID and the 141 expected runs typed in by hand)
    _publish_json(work / PLAN_FILE, {
        "pid": os.getpid(), "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "build": manifest["BUILD"], "repeat": repeat,
        "quick": quick, "release": release, "only": sorted(only) if only else None, "soak": soak,
        "runs": planned, "recovered_runs": len(recovered)})
    canaries = list(sc.CANARIES.items())
    if linux:
        server = sc.Server(bind=lx.HOST_IP, port=sport)
    else:
        server = sc.Server()
    if linux:                                          # the browser must show a page before 55 minutes of scenarios are spent
        try:
            lx.smoke(direct, server, work, say=say)
        except Exception:
            server.close()
            doh.close()
            certsrv.close()
            lx.netns_down()
            raise
    events, artifacts, scen_hosts = [], {}, {}
    checkpoints = work / CHECKPOINT_DIR
    streams = {"page_results": server.results, "page_requests": server.requests, "doh_queries": doh.queries}
    for row, _receipt in recovered:
        run_id, art = row["scenario_run"], row["artifact"]
        events.extend(row["events"])
        artifacts[run_id] = art
        for name, observations in row["observations_since_previous_checkpoint"].items():
            streams[name].extend(observations)
    offsets = {name: len(rows) for name, rows in streams.items()} if recovered else dict.fromkeys(streams, 0)
    closed_port = se.free_port()                       # nothing listens here: the lan-probe's loopback target
    try:
        checkpoints.mkdir(exist_ok=bool(recovered))
        for name, target, secs, args, hosts, watch in sc.SCENARIOS:
            if only and name not in only:
                continue
            scen_hosts[name] = hosts
            target = sc.target_for(name, target, certsrv.ports(), closed_port)
            prefs = sc.prefs_for(name, server.bind, server.port)
            secs = sc.QUICK.get(name, secs) if quick else secs
            if name == "startup-idle" and soak:
                secs = int(soak)
            watch = min(watch, 10) if quick else watch
            copies = {"direct": direct, "proxied": proxied, "dns-controlled": dnsctl, "poisoned": proxied}
            modes = [(m, copies[m]) for m in modes_for(name, quick)]
            for rep in range(repeat):
                for mode, bdir in modes:
                    run_id = f"{name}-r{rep}-{mode}"
                    if run_id in artifacts:
                        continue
                    say(f"  {name} [{mode}] run {rep + 1}/{repeat}: {secs} s + {watch} s after shutdown")
                    try:                       # owner 2026-10-18: the ETA from the plan and this run's measured overhead
                        from ..core import eta as _eta
                        say("    " + _eta.human(_eta.leakgate(work, repeat, quick)))
                    except Exception:  # noqa: BLE001 - an estimate never stops a gate
                        pass
                    started_at, started_tick = time.time(), time.monotonic()
                    if linux:
                        allowed = [v for e in allow.get("entries", []) if e.get("kind") in ("dns", "dest") for v in e.get("values", [])] + list(hosts)
                        ev, art = lx.run_one(bdir, server.url(target), secs, args, work / "runs",
                                             f"{name}-r{rep}", mode, canaries, port, watch, allowed, say=say, prefs=prefs,
                                             graceful=name in sc.GRACEFUL, poison=mode == "poisoned", confdir=ca.parent)
                    else:
                        ev, art = se.run_one(bdir, server.url(target), secs, args, work / "runs", f"{name}-r{rep}", mode, canaries,
                                             proxy_port=port, watch=watch, packets=packets and mode == "direct", say=say,
                                             graceful=name in sc.GRACEFUL, poison=mode == "poisoned", prefs=prefs)
                    for e in ev:
                        e["scenario"], e["rep"] = name, rep
                    if name == "page" and mode == "proxied" and not any(e["sensor"] == "mitm" and "anthropic" in e["value"] for e in ev):
                        ev = [*ev, {"scenario": name, "mode": mode, "sensor": "mitm", "kind": "proxy-bypass",
                                    "value": "proxy did not take", "detail": "the page itself never reached mitmproxy"}]
                    events.extend(ev)
                    artifacts[run_id] = art
                    try:
                        offsets = _scenario_checkpoint(checkpoints, run_id, started_at, time.monotonic() - started_tick,
                                                       ev, art, streams, offsets)
                        if identity and len(records) == len(artifacts) - 1:
                            row = json.loads((checkpoints / f"{run_id}.json").read_text(encoding="utf-8"))
                            records[run_id] = {"row": restart.digest(row), "files": restart.files(work, art, _sha)}
                            save_restart("running")
                    except (OSError, ValueError) as e:
                        say(f"  checkpoint for {run_id} unavailable: {e}")
    finally:
        _write_partial(work, events, artifacts)
        if packets and not linux:
            se.close_packet_sensor()
            se.dnsclient_restore(dns_prev)
        server.close()
        doh.close()
        certsrv.close()
        if fw_name:
            extras.firewall_unblock(fw_name)
        if linux:
            lx.netns_down()
        if identity and records:
            clean = lx.namespace_idle() if linux else restart.windows_network() == network
            if clean:
                save_restart("ready")

    # the controlled resolver's own log is a sensor: every name the browser asked for, answered or not
    for q in doh.queries:
        events.append({"scenario": "(dns-controlled)", "mode": "dns-controlled", "sensor": "doh-server", "kind": "dns", "value": q["name"],
                       "detail": f"type {q['type']} {'answered' if q['answered'] else 'NXDOMAIN'}", "rep": 0})
        for ip in q.get("ips", []):                   # proposal F: the address the controlled resolver answered with
            events.append({"scenario": "(dns-controlled)", "mode": "dns-controlled", "sensor": "doh-server", "kind": "dns-a",
                           "value": q["name"], "ip": ip, "rep": 0})
    fail, lists = judge(events, allow, scen_hosts, [direct, proxied, dnsctl], server.results, repeat, packets, quick)
    afail, alists = action_checks(set(scen_hosts), events, server.results, server.requests, packets)
    for pol, items in afail.items():
        fail[pol].extend(items)
    lists.update(alists)
    (work / "page-results.json").write_text(json.dumps(server.results, indent=1), encoding="utf-8")
    # fallbacks under poisoned responses: a host seen only when every answer was garbage
    for scen in sc.POISONED:
        normal = {e["value"] for e in events if e["scenario"] == scen and e["mode"] == "proxied" and e["kind"] == "dest"}
        for e in events:
            if e["scenario"] == scen and e["mode"] == "poisoned" and e["kind"] == "dest" and e["value"] not in normal:
                fail["NETWORK_POLICY"].append(f"[{scen}/poisoned] fallback destination under malformed responses: {e['value']}")
    # certificate validation
    certs = next((r["certs"] for r in server.results if isinstance(r, dict) and "certs" in r), None)
    if only is None or "certs" in only:
        if not certs:
            fail["TLS_POLICY"].append("the certificate page never reported")
        else:
            for k in ("expired", "wronghost", "selfsigned"):
                if certs.get(k) == "loaded":
                    fail["TLS_POLICY"].append(f"a {k} certificate was ACCEPTED")
    # plaintext: any http:// request to a non-local host
    for e in events:
        if e["kind"] == "dest" and str(e.get("detail", "")).startswith("http://") and not e["value"].startswith(("127.", "localhost")):
            fail["TLS_POLICY"].append(f"[{e['scenario']}/{e['mode']}] plaintext HTTP to {e['value']}")
    # graceful shutdown
    for e in events:
        if e["kind"] == "shutdown-failed":
            fail["SHUTDOWN_POLICY"].append(e["value"])
    # periodicity and TLS details (reports; vendor periodicity already fails the network rows)
    flows = []
    for key, art in artifacts.items():
        m = Path(art.get("mitm") or "")
        if m.is_file():
            flows += [json.loads(l) for l in m.read_text(encoding="utf-8").splitlines() if l.strip()]
    period = extras.periodicity(flows)
    tls = []
    for key, art in artifacts.items():
        if art.get("pcap"):
            tls += extras.tls_details(art["pcap"], set(art.get("local_ports") or []))
    for t_ in tls:
        if t_.get("server_version") in ("0x301", "0x302", "0x300"):
            fail["TLS_POLICY"].append(f"TLS below 1.2 negotiated with {t_.get('sni')}: {t_['server_version']}")
    (work / "periodicity.json").write_text(json.dumps(period, indent=1), encoding="utf-8")
    (work / "tls.json").write_text(json.dumps(tls, indent=1), encoding="utf-8")
    # regression against the approved baseline of the previous release
    base_path = owner_root / "leakgate" / "baseline.json"
    if base_path.is_file():
        base = json.loads(base_path.read_text(encoding="utf-8"))
        counts = {}
        for f_ in flows:
            if f_.get("kind") == "http":
                counts[f_["host"]] = counts.get(f_["host"], 0) + 1
        for h, n in counts.items():
            b = base.get("request_counts", {}).get(h)
            if b is None:
                fail["REGRESSION_POLICY"].append(f"{h}: not in the baseline of {base.get('release')}")
            elif n > 2 * max(b, 1):
                fail["REGRESSION_POLICY"].append(f"{h}: {n} requests vs {b} in the baseline of {base.get('release')}")
    else:
        fail["REGRESSION_POLICY"].append(NO_BASELINE + ": the maintainer seeds it with leakgate-baseline from a release run that failed only on this")
    if not packets:
        fail["TLS_POLICY"].append("packet sensor not run: negotiated TLS versions unverified")
    if repeat >= 3:
        fail["REPRODUCIBILITY_POLICY"].extend(reproducibility(events, repeat, allow))
    for p in al.problems(allow) + al.scope_problems(allow):
        fail["ALLOWLIST_POLICY"].append(p)
    if not allow.get("entries"):
        fail["ALLOWLIST_POLICY"].append(f"no allowlist at {allow_path}")
    say("  static source audit ...")
    st = audit.static_audit(workdir_tree, dispositions, n_minus_1_tree)
    fail["SOURCE_POLICY"].extend(source_messages(st))
    say("  binary audit ...")
    bi = audit.binary_audit(direct, previous_zip, dispositions, allow)
    fail["BINARY_POLICY"].extend(vendor_messages(bi))
    if not previous_zip:
        fail["BINARY_POLICY"].append("no previous release to diff against")
    if bi["unapproved_new"]:
        fail["BINARY_POLICY"].append(f"{len(bi['unapproved_new'])} embedded host(s) new since release N-1 without an approved disposition: {bi['unapproved_new'][:8]}")

    say("  executable and dependency audits ...")
    ex = audit.executable_audit(direct, previous_zip, dispositions)
    if ex["unapproved_new"]:
        fail["BINARY_POLICY"].append(f"{len(ex['unapproved_new'])} executable/DLL(s) new since release N-1 without an approved disposition: {ex['unapproved_new'][:6]}")
    if ex["unexpected_network_imports"]:
        fail["BINARY_POLICY"].append(f"binaries importing network libraries they should not: {dict(list(ex['unexpected_network_imports'].items())[:4])}")
    prev_lock = previous_cargo_lock(n_minus_1_tree, workdir_tree)
    dep = audit.dependency_audit(workdir_tree, prev_lock, dispositions)
    if not prev_lock:
        fail["DEPENDENCY_POLICY"].append("no previous Cargo.lock to compare with")
    elif dep["unapproved_new"]:
        fail["DEPENDENCY_POLICY"].append(f"{len(dep['unapproved_new'])} Rust crate(s) new since release N-1 without an approved disposition"
                                         + (f"; network-capable: {dep['network_capable_new']}" if dep["network_capable_new"] else "") + f": {dep['unapproved_new'][:8]}")
    (work / "executables.json").write_text(json.dumps(ex, indent=1), encoding="utf-8")
    (work / "dependencies.json").write_text(json.dumps(dep, indent=1), encoding="utf-8")
    result = {**{k: manifest[k] for k in ("BUILD", "VERSION", "SOURCE", "BINARY_SHA256", "OS", "KERNEL", "ARCHITECTURE",
                                           "NETWORK_CONFIGURATION", "PROFILE_CONFIGURATION", "HARNESS_VERSION")},
              "TEST_RUN": work.name, "DNS_CONFIGURATION": "system resolver (Windows DNS Client)",
              "FIREWALL_CONFIGURATION": "none (Windows, not the spec's DROP namespace)"}
    for p in POLICIES:
        result[p] = "PASS" if not fail[p] else "FAIL"
    for k, v in lists.items():
        result[k] = sorted(set(v))
    result["WHY"] = {p: fail[p][:40] for p in POLICIES if fail[p]}
    result["FINAL_RESULT"] = "PASS" if all(result[p] == "PASS" for p in POLICIES) else "FAIL"
    result["ARTIFACTS"] = str(work)

    (work / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    (work / "source-inventory.json").write_text(json.dumps(st, indent=1), encoding="utf-8")
    (work / "binary-hosts.json").write_text(json.dumps(bi, indent=1), encoding="utf-8")
    (work / "artifacts.json").write_text(json.dumps(artifacts, indent=1, default=str), encoding="utf-8")
    for kind, fname in (("dest", "destinations.observed"), ("dns", "dns.observed"), ("listener", "sockets.observed")):
        (work / fname).write_text("\n".join(sorted({f"{e['value']}\t{e['scenario']}\t{e['sensor']}" for e in events if e["kind"] == kind})) + "\n", encoding="utf-8")
    (work / "destinations.new").write_text("\n".join(result["UNEXPECTED_DESTINATIONS"]) + "\n", encoding="utf-8")
    (work / "dns.new").write_text("\n".join(result["UNEXPECTED_DNS"]) + "\n", encoding="utf-8")
    (work / "sockets.new").write_text("\n".join(result["UNEXPECTED_SOCKETS"]) + "\n", encoding="utf-8")
    result["PERIODIC_HOSTS"] = {h: v for h, v in period.items() if v["regular"]}
    _publish_json(work / "test-results.json", result)
    (work / "partial.txt").unlink(missing_ok=True)       # the run finished
    return result, events, st, bi



# policies whose items come from judge() over the stored events (the rest come from audits, the baseline or counts)
JUDGED = ("NETWORK_POLICY", "TELEMETRY_POLICY", "DNS_POLICY", "PROCESS_POLICY", "FILESYSTEM_POLICY", "SOCKET_POLICY",
          "WEBRTC_POLICY", "PROXY_POLICY", "IPV6_POLICY", "CANARY_POLICY", "SHUTDOWN_POLICY")
_JUDGE_ITEM = re.compile(r"^\[[^\]/]+/[^\]/]+/[^\]]+\] ")


NECKO_LOG = re.compile(r"^necko-(?P<scen>.+)-r(?P<rep>\d+)-(?P<mode>direct)\.log")


def recorded_lookups(run_dir, events):
    """The build's own resolver results (proposal A) read from the necko logs a run RECORDED in runs/: the same
    evidence, read again, nothing re-measured. The logs are the source; the derived necko-dns dns-a events in
    events.jsonl are replaced by this (strip them first: with_recorded_lookups), so a reader fix reaches old runs
    (2026-10-19: the first reader cut IPv6 addresses ending in "::" and the newtab re-run stored them cut)."""
    texts = {}
    for f in sorted((Path(run_dir) / "runs").glob("necko-*-direct.log*")):
        m = NECKO_LOG.match(f.name)
        if m:
            key = (m["scen"], m["mode"], int(m["rep"]))
            texts[key] = texts.get(key, "") + f.read_text(encoding="utf-8", errors="replace")
    out = []
    for (scen, mode, rep), text in texts.items():
        out += se.necko_lookups(text, {"scenario": scen, "mode": mode, "rep": rep})
    return out


def with_recorded_lookups(run_dir, events):
    """events with the necko-dns dns-a rows re-derived from the run's own logs (kept as they were when it has none)."""
    fresh = recorded_lookups(run_dir, events)
    if not fresh:
        return events
    return [e for e in events if not (e.get("kind") == "dns-a" and e.get("sensor") == "necko-dns")] + fresh


def rejudge(run_dir, owner_root, why="", dependency_baseline=None, rerun=None):
    """Judge a finished run again with the current judge and allowlist: the SAME evidence (events.jsonl, the page
    results), nothing re-measured. Items judge() produces are replaced; every other item (action checks, audits,
    regression, reproducibility) is carried over unchanged, so a re-judge can only remove judging errors. The original
    result is kept as test-results.original.json and the new one says REJUDGED: what changed, when, and why.
    2026-10-06: build 27 run 20261005-200543 failed on another program's QUIC and TCP packets, a cached-DNS address
    of the ad blocker's list host and the laptop's changed LAN address; re-measuring would have cost four hours."""
    run_dir, owner_root = Path(run_dir), Path(owner_root)
    old = json.loads((run_dir / "test-results.json").read_text(encoding="utf-8"))
    orig = run_dir / "test-results.original.json"
    if not orig.is_file():
        orig.write_text(json.dumps(old, indent=1), encoding="utf-8")
    events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    events = with_recorded_lookups(run_dir, events)
    allow = al.load(al.path_for(owner_root))
    scen_hosts = {name: hosts for name, _t, _s, _a, hosts, _w in sc.SCENARIOS}
    pr = run_dir / "page-results.json"
    results = json.loads(pr.read_text(encoding="utf-8")) if pr.is_file() else []
    copies = [run_dir / "build-direct", run_dir / "build-proxied", run_dir / "build-dns"]
    reps = {e.get("rep", 0) for e in events}
    fail, lists = judge(events, allow, scen_hosts, copies, results, repeat=len(reps), packets=True, quick=False)
    rerun_note = None
    if rerun:
        fail, lists, rerun_note = _fold_rerun(run_dir, Path(rerun), fail, lists, allow, scen_hosts)
    new, changes = dict(old), {}
    why_old = old.get("WHY", {})
    dep_items = None
    if dependency_baseline:
        # owner 2026-10-19 (proposal D): the crates are compared with a NAMED earlier build's Cargo.lock (a git ref in
        # the ported tree), the run's own evidence otherwise unchanged
        tree, ref = dependency_baseline
        r = fkproc.run(["git", "-C", str(tree), "show", f"{ref}:Cargo.lock"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
        if r.returncode != 0 or not r.stdout:
            raise ValueError(f"no Cargo.lock at {ref} in {tree}: {r.stderr.strip()[:200]}")
        disp_path = owner_root / "leakgate" / "dispositions.json"
        dispositions = json.loads(disp_path.read_text(encoding="utf-8")) if disp_path.is_file() else {}
        dep = audit.dependency_audit(tree, r.stdout, dispositions)
        items = ([f"{len(dep['unapproved_new'])} Rust crate(s) new since {ref} without an approved disposition"
                  + (f"; network-capable: {dep['network_capable_new']}" if dep["network_capable_new"] else "")
                  + f": {dep['unapproved_new'][:8]}"] if dep["unapproved_new"] else [])
        dep_items = items
        (run_dir / f"dependencies.vs-{ref}.json").write_text(json.dumps(dep, indent=1), encoding="utf-8")
    for pol in POLICIES:
        if pol in JUDGED:
            items = fail[pol] + [x for x in why_old.get(pol, []) if not _JUDGE_ITEM.match(x)]
        elif pol == "DEPENDENCY_POLICY" and dep_items is not None:
            items = dep_items
        elif pol == "ALLOWLIST_POLICY":
            items = al.problems(allow) + al.scope_problems(allow) + ([] if allow.get("entries") else ["no allowlist"])
        else:
            items = why_old.get(pol, []) if old.get(pol) != "PASS" else []
        status = "PASS" if not items else "FAIL"
        if status != old.get(pol) or items[:40] != why_old.get(pol, []):
            changes[pol] = {"before": old.get(pol), "after": status, "removed": [x for x in why_old.get(pol, []) if x not in items],
                            "added": [x for x in items if x not in why_old.get(pol, [])][:40]}
        new[pol] = status
        if items:
            new.setdefault("WHY", {})[pol] = items[:40]
        else:
            new.get("WHY", {}).pop(pol, None)
    for k, v in lists.items():
        new[k] = sorted(set(v))
    new["FINAL_RESULT"] = "PASS" if all(new[p] == "PASS" for p in POLICIES) else "FAIL"
    new["REJUDGED"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "why": why, "changes": changes,
                       "original": orig.name, "evidence": "events.jsonl and page-results.json of this run, unchanged"
                       + (f"; {rerun_note}" if rerun_note else "")}
    (run_dir / "test-results.json").write_text(json.dumps(new, indent=1), encoding="utf-8")
    return new, changes

def _fold_rerun(run_dir, rerun_dir, fail, lists, allow, scen_hosts):
    """Owner 2026-10-19 ("re-run newtab"): the judged items of the scenarios a partial RELEASE run of the SAME build
    re-measured replace the full run's items for those scenarios only; everything else of the full run stands.
    Refused unless the re-run is a release-mode run limited to named scenarios, of the same BUILD."""
    plan = json.loads((rerun_dir / "gate-plan.json").read_text(encoding="utf-8"))
    full_res = json.loads((run_dir / "test-results.json").read_text(encoding="utf-8"))
    re_res = json.loads((rerun_dir / "test-results.json").read_text(encoding="utf-8"))
    only = set(plan.get("only") or [])
    if not plan.get("release") or not only:
        raise ValueError(f"{rerun_dir.name} is not a release-mode run limited to named scenarios (only={plan.get('only')})")
    if str(re_res.get("BUILD")) != str(full_res.get("BUILD")):
        raise ValueError(f"{rerun_dir.name} measured build {re_res.get('BUILD')}, not {full_res.get('BUILD')}")
    ev = [json.loads(l) for l in (rerun_dir / "events.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    ev = with_recorded_lookups(rerun_dir, ev)
    pr = rerun_dir / "page-results.json"
    results = json.loads(pr.read_text(encoding="utf-8")) if pr.is_file() else []
    copies = [rerun_dir / "build-direct", rerun_dir / "build-proxied", rerun_dir / "build-dns"]
    rfail, rlists = judge(ev, allow, scen_hosts, copies, results, repeat=len({e.get("rep", 0) for e in ev}),
                          packets=True, quick=False)
    tag = re.compile(r"^\[([^\]/]+)/")

    def scen_of(item):
        m = tag.match(item)
        return m.group(1) if m else None
    merged = {p: [x for x in fail[p] if scen_of(x) not in only] + [x for x in rfail[p] if scen_of(x) in only]
              for p in fail}
    mlists = {k: [x for x in v if scen_of(x) not in only] + [x for x in rlists.get(k, []) if scen_of(x) in only]
              for k, v in lists.items()}
    return merged, mlists, f"scenarios {sorted(only)} from re-run {rerun_dir.name} (same build, release mode)"


NO_BASELINE = "no approved baseline (leakgate/baseline.json)"


def bootstrap_eligible(results, owner_root):
    """The first baseline. REGRESSION fails while no baseline exists, and a baseline came only from a release PASS,
    so none could ever be made (found 2026-10-02). A release run whose ONLY failure is that missing baseline may
    seed it; every other rule must have passed. Returns (ok, why)."""
    if (Path(owner_root) / "leakgate" / "baseline.json").is_file():
        return False, "a baseline already exists: only a release PASS may replace it"
    if not results.get("release_run"):
        return False, "not a release run"
    failed = [p for p in POLICIES if results.get(p) != "PASS"]
    if failed != ["REGRESSION_POLICY"]:
        return False, "other rules failed too: " + ", ".join(p for p in failed if p != "REGRESSION_POLICY")
    why = (results.get("WHY") or {}).get("REGRESSION_POLICY") or []
    if not why or any(not str(w).startswith(NO_BASELINE) for w in why):
        return False, "REGRESSION failed for a reason other than the missing baseline"
    return True, "a release run in which every rule passed except the missing baseline"


def save_baseline(run_dir, owner_root, release, bootstrap=False, decisions=None):
    """After an approved release PASS: request counts per host become the regression baseline."""
    run_dir = Path(run_dir)
    counts = {}
    for m in (run_dir / "runs").glob("mitm-*.jsonl"):
        for l in m.read_text(encoding="utf-8").splitlines():
            f = json.loads(l)
            if f.get("kind") == "http":
                counts[f["host"]] = counts.get(f["host"], 0) + 1
    out = {"release": release, "from_run": run_dir.name, "bootstrap": bool(bootstrap), "decisions": decisions,
           "request_counts": counts}
    p = Path(owner_root) / "leakgate" / "baseline.json"
    p.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return p
