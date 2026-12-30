import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# The runner's mark: without it a loaded test file cannot reach the state folder (fieldkit/core/settings.py
# ran_outside_runner). Set before any test file is imported; children inherit it and load no test file anyway.
os.environ["FIELDKIT_TEST_ISOLATED"] = "1"
os.environ["FIELDKIT_ALARM_SCREEN"] = "off"     # no test puts a real notice on a screen (G19.470: a Windows runner kept a powershell)

# Every child `python -m fieldkit` a test starts imports the Fieldkit UNDER TEST too, not whichever checkout pip
# installed (2026-10-19: in a second working tree the installed main checkout answered, and a test failed for a
# reason that was not the code's). Children inherit the environment.
import os as _os_root  # noqa: E402
_os_root.environ["PYTHONPATH"] = _os_root.pathsep.join(
    p for p in (str(Path(__file__).resolve().parents[1]), _os_root.environ.get("PYTHONPATH", "")) if p)

# Tests that read a child's output see all of it; tests/test_output_budget.py turns the limit on itself.
_os_root.environ["FIELDKIT_BUDGET"] = "off"
# `ship push --auto` of this checkout would take the merge train (batch.yaml train.repos); the older tests mean the
# one-PR path. tests/test_train_mode.py turns the train on itself.
_os_root.environ["FIELDKIT_TRAIN"] = "off"
_os_root.environ["FIELDKIT_AUTOWATCH"] = "off"   # task start must not spawn a real watcher in tests

# Job places are bounded by the machine (routing.places) and a CI runner has 4 cores: the older tests count against
# the configured number, on a machine that carries it. tests/test_routing.py passes small machines itself.
from fieldkit.lifecycle import routing as _routing  # noqa: E402
_routing.MACHINE = lambda: {"cores": 64, "ram_gb": 256.0, "free_gb": 128.0, "temp_c": None, "hot": None}

from fieldkit.core.host import host  # noqa: E402


def own_temproot(temp, user):
    """-> a temp root of our own when pytest's shared `pytest-current` link cannot be read, else "".

    A run started as administrator leaves a link the person's own runs may not even look at; every later run then ends
    in "Access is denied" and every proof on that computer is refused (2026-12-18 to 23, the L15)."""
    try:
        os.stat(os.path.join(temp, f"pytest-of-{user}", "pytest-current"))
    except PermissionError:
        own = os.path.join(temp, "fk-pytest")
        os.makedirs(own, exist_ok=True)
        return own
    except OSError:
        pass                                               # no link, or it points at nothing: pytest replaces it itself
    return ""


def _use_own_temproot():
    import getpass
    import tempfile
    if not os.environ.get("PYTEST_DEBUG_TEMPROOT") and (own := own_temproot(tempfile.gettempdir(), getpass.getuser())):
        os.environ["PYTEST_DEBUG_TEMPROOT"] = own


_use_own_temproot()

windows_only = pytest.mark.skipif(not host()["is_windows"], reason="Windows-only behaviour")
linux_only = pytest.mark.skipif(not host()["is_linux"], reason="Linux-only behaviour")


def _can_symlink():
    import tempfile
    d = Path(tempfile.mkdtemp(prefix="fieldkit-symlink-probe-"))
    try:
        (d / "l").symlink_to(d / "t")
        return True
    except OSError:
        return False


# Windows lets an account make symbolic links only as administrator or with Developer Mode on (WinError 1314).
# The GitHub runner is an administrator, so these tests pass there and failed only in this laptop's commit hook.
needs_symlinks = pytest.mark.skipif(not _can_symlink(), reason="this account cannot create symbolic links "
                                    "(Windows: administrator or Developer Mode, WinError 1314)")


# Tests never write into the real MCP flight recorder (subprocesses inherit this too).
import os as _os
import tempfile as _tempfile

# The pre-commit hook runs the tests with GIT_INDEX_FILE / GIT_DIR set. Any test that runs git in a temporary
# repository would then read and WRITE Fieldkit's own index (2026-10-01: foreign files ended up in it and the next
# commit was refused). Tests must never inherit git's repository-selecting variables.
for _k in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_PREFIX", "GIT_OBJECT_DIRECTORY",
           "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE",
           "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL",
           "GIT_COMMITTER_DATE", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"):
    _os.environ.pop(_k, None)
# `git -c user.name=... commit` hands the hook its -c values in GIT_CONFIG_PARAMETERS (and git config --env style in
# GIT_CONFIG_KEY_n/VALUE_n): the tests then saw an identity and the no-identity rule failed only in the hook (2026-10-16).
for _k in [k for k in _os.environ if k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]:
    _os.environ.pop(_k, None)
# Tests run with NO git identity, as on the GitHub runners (owner 2026-10-16: "can't this be a deterministic tool?").
# Three times code that commits or tags worked here, where the owner's ~/.gitconfig names him, and failed or went
# silent on CI: apidrift/companions commits (2026-10-15), the archive tag of ship prune (2026-10-16). With the global
# and system config hidden, such code fails in the pre-commit hook on this machine, before anything is pushed.
# Code that needs an identity must bring one (task.checkpoint's IDENT, shiprelease._ident) or say none is set.
_os.environ["GIT_CONFIG_GLOBAL"] = _os.path.join(_tempfile.mkdtemp(prefix="fieldkit-test-gitconfig-"), "empty")
open(_os.environ["GIT_CONFIG_GLOBAL"], "w").close()
_os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
_os.environ["FIELDKIT_AUTO_UPDATE"] = "off"   # I-45: no room-hook test may start a real update
_os.environ["FIELDKIT_EAR_START"] = "off"   # G14.27: no check-in test may start a real background ear
_os.environ["FIELDKIT_MODE_ASK"] = "off"   # the once-per-session mode question would prefix every room-hook text; its own tests turn it on
# 2026-10-26: tests that run the real pre-commit hook on a temporary repo must not write their pass/refused rows
# into the real state/testcost log (fieldkit testcost report would count fake refusals as caught bugs).
_os.environ["FIELDKIT_TESTCOST_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-testcost-")
for _k in ("EMAIL", "GIT_EDITOR"):
    _os.environ.pop(_k, None)
# 2026-11-11: a headless job's session (fieldkit task start) exports FIELDKIT_JOB_DIR and its model in ANTHROPIC_MODEL;
# the pre-commit hook inherited both and three tests failed only inside a job (the zero hook read the live job, the
# spawn guard refused "opus" before the fake ran), never on CI. Tests run as on the GitHub runners: neither is set.
for _k in ("FIELDKIT_JOB_DIR", "ANTHROPIC_MODEL"):
    _os.environ.pop(_k, None)
# G11.42: the next-order Stop hook keeps its leases, orders and free list in a temporary folder, never the real one.
_os.environ["FIELDKIT_NEXTORDER_HOME"] = _tempfile.mkdtemp(prefix="fieldkit-test-nextorder-")
_os.environ["FIELDKIT_RECORDER"] = _os.path.join(_tempfile.mkdtemp(prefix="fieldkit-test-recorder-"), "mcp.jsonl")
_os.environ["FIELDKIT_OFFICE_BACKUPS"] = _tempfile.mkdtemp(prefix="fieldkit-test-office-backups-")
# C6 (2026-10-28): the tool router's hook also runs the room, the net lease and the hog registry, so a test that calls
# toolrouter.hook must not write a room line, check a station in or register a process in the real state.
_os.environ["FIELDKIT_ROOM_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-room-")
# The room hook runs the agent-models guard; keep it off the real ~/.claude and give it correct templates so
# hook tests stay silent on a CI runner whose home has no agent files.
_os.environ["FIELDKIT_CLAUDE_HOME"] = _tempfile.mkdtemp(prefix="fieldkit-test-claude-")
_os.environ["FIELDKIT_AGENT_MODELS_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-agentmodels-")
_os.environ["FIELDKIT_AGENT_MODELS_TRASH"] = _tempfile.mkdtemp(prefix="fieldkit-test-agenttrash-")
from fieldkit.tokens.agent_models import write_templates as _wt  # noqa: E402
_wt(_os.path.join(_os.environ["FIELDKIT_CLAUDE_HOME"], "agents"))
_os.environ["FIELDKIT_HOG_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-hog-")
_os.environ["FIELDKIT_COORDINATION_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-coordination-")
# 2026-12-24: two hook tests with a made-up transcript wrote their meters into the real state/rotate, every run
_os.environ["FIELDKIT_ROTATE_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-rotate-")
# 2026-11-16: refusals.record() with no root wrote fixture rows into the real state/refusals.jsonl, which
# refusals.push sends over the cable as LEDGER1 notes: Windows test runs flooded the VAIO Zero. Tests write elsewhere.
_os.environ["FIELDKIT_REFUSALS_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-refusals-")
# 2026-12-24: a test's inbox item replaced the owner's real state/INBOX.md ("vaio does not answer on the cable").
_os.environ["FIELDKIT_PAGES_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-pages-")
_os.environ["FIELDKIT_SCORECARD_CACHE"] = _os.path.join(_tempfile.mkdtemp(prefix="fieldkit-test-scorecard-"), "reads.sqlite")
# The same day: 8,300 logs of tools the tests ran lay in the real state/agent/logs.
_os.environ["FIELDKIT_AGENT_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-agent-")
_os.environ["FIELDKIT_OVERRIDES_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-overrides-")   # no test pass is real
# The STOP file fieldkit works with when nothing is replaced: the one a test meets when another test left it behind
# (2026-12-23, run 51215873853: a guard test answered "STOPPED by the owner"). Read here, before any test changes
# the home folder. The state folder itself is NOT moved for every test: many tests keep apart by their home folder,
# and one shared folder joined their inboxes (the first try of this repair turned three Windows tests red).
_HOME_AT_START = _os.path.expanduser("~")          # the machine's own home: every test gets another one (_own_home_folder)
_STOP_LEFT = _os.path.join(_os.environ.get("FIELDKIT_AUTOPILOT_STATE")
                           or _os.path.join(_HOME_AT_START, ".fieldkit", "autopilot"), "STOP")
# The Zero anchor (fieldkit/zero/anchor.py) is rewritten by hooks and `fieldkit zero`: never the real one.
_os.environ["FIELDKIT_ZERO_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-zero-")
# 2026-12-27: a sync test with a made-up pip wrote this computer's real wheel stamp (source: its own pytest folder);
# the installed fk then found no rules/ and three commands crashed. The stamp of the tests is their own file.
_os.environ["FIELDKIT_WHEEL_STAMP"] = _os.path.join(_tempfile.mkdtemp(prefix="fieldkit-test-wheelstamp-"), "fieldkit-wheel.json")
# 2026-12-24: a strikes test told every real session "CI #166 finished: PARKED - feat/x"; no such branch exists
_os.environ["FIELDKIT_CIWAIT_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-ciwait-")
# Gorilla.Analytics: mined data and the shared GitHub cache/limit file are never the real ones in a test.
_os.environ["FIELDKIT_ANALYTICS_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-analytics-")
_os.environ["FIELDKIT_GH_CACHE"] = _tempfile.mkdtemp(prefix="fieldkit-test-ghcache-")
_os.environ["FIELDKIT_GH_PACE_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-ghpace-")   # a faked refusal holds no real caller
_os.environ["FIELDKIT_GH_PACE"] = "off"   # a faked gh waits for nobody; test_ghpace.py turns it on
# Tests never reach the real cable (2026-10-28, item 22: the C6 hook test's child process checked fixture stations
# in to a "far" Zero over the REAL cable; the VAIO got claude:zzzzzzzz@... -> claude:aaaaaaaa@HOSTA). Every address
# of the real household (and the cable's own 10.77.0.0/30) is refused at socket.connect, here and in every child
# (fieldkit/core/offline.py), each refusal is logged so a test that swallows it still fails (_no_real_cable below),
# and the Zero cable channel writes to a fake file instead of calling the link (fieldkit/zero/channels.py).
def _real_peer_addresses():
    import json as _json
    real = Path(_os.environ.get("FIELDKIT_LINK_HOME") or (Path.home() / ".fieldkit" / "link"))
    out = {"10.77.0.0/30"}
    try:
        h = _json.loads((real / "household.json").read_text(encoding="utf-8"))
        out.update(a for d in h.get("devices", []) if d.get("name") != h.get("me") for a in d.get("address", []))
    except (OSError, ValueError, AttributeError):
        pass
    try:
        out.add(_json.loads((real / "link.json").read_text(encoding="utf-8"))["peer"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return sorted(a for a in out if a)


_os.environ["FIELDKIT_BLOCKED_PEERS"] = ",".join(_real_peer_addresses())
_os.environ["FIELDKIT_BLOCKED_PEERS_LOG"] = _os.path.join(_tempfile.mkdtemp(prefix="fieldkit-test-cable-"), "refused")
_os.environ["FIELDKIT_FAKE_CABLE"] = _os.path.join(_tempfile.mkdtemp(prefix="fieldkit-test-cable-"), "sent.jsonl")
# The net's hook also reads what came over the cable (C2): never the real link inbox (the owner's notes) in a test.
_os.environ["FIELDKIT_LINK_HOME"] = _tempfile.mkdtemp(prefix="fieldkit-test-link-")
# R9: SessionStart starts the agents' room (fieldkit/hub/client.py ensure); a test that runs the hook must not leave one.
_os.environ["FIELDKIT_HUB_NOAUTO"] = "1"


# Tests never look a name up on the real network (2026-10-06: during the build 27 release leak test the commit hook's
# test run resolved incoming.telemetry.mozilla.org, www.anthropic.com and ublockorigin.github.io, and the gate's DNS  telemetry-ok: test fixture
# witness had to work out that it was not the browser). Loopback names and IP literals still resolve.
import ipaddress as _ip
import socket as _socket

_real_getaddrinfo = _socket.getaddrinfo


def _offline_getaddrinfo(host, *args, **kwargs):
    h = host.decode() if isinstance(host, bytes) else host
    if h in (None, "", "localhost") or str(h).endswith(".localhost"):
        return _real_getaddrinfo(host, *args, **kwargs)
    try:
        _ip.ip_address(str(h).strip("[]"))
        return _real_getaddrinfo(host, *args, **kwargs)
    except ValueError:
        raise _socket.gaierror(11001, f"tests are offline: {h} was not looked up")


def _offline_gethostbyaddr(addr):
    raise _socket.herror(1, f"tests are offline: no reverse lookup of {addr}")


_socket.getaddrinfo = _offline_getaddrinfo
_socket.gethostbyaddr = _offline_gethostbyaddr

# 2026-10-19: the guard above covers this process only; the canary registry test's CHILDREN resolved
# incoming.telemetry.mozilla.org on every run. Every child a test starts inherits this environment and is offline too  telemetry-ok: test fixture
# (a fieldkit child on import, any other Python child through fieldkit/core/offline_site/sitecustomize.py).
from fieldkit.core import offline as _offline

_os.environ.update(_offline.child_env())
_offline.install_peer_guard()


_REFUSED_LOG = _os.environ["FIELDKIT_BLOCKED_PEERS_LOG"]


def _refused_size():
    try:
        return _os.path.getsize(_REFUSED_LOG)
    except OSError:
        return 0


@pytest.fixture(autouse=True)
def _zero_switch_on(monkeypatch, tmp_path_factory):
    """G13.11 part 10: a new install has Zero OFF; the suite tests the net, so the switch is ON unless a test sets its own."""
    f = tmp_path_factory.mktemp("zeroswitch") / "switch.json"
    f.write_text('{"enabled": true, "offered": true}', encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_ZERO_SWITCH", str(f))


from fieldkit.core import settings as _settings  # noqa: E402
_real_state_root = _settings.state_root
from fieldkit import proc as _proc  # noqa: E402
import shutil as _shutil  # noqa: E402
import _patchleak  # noqa: E402 - here, never in a teardown: a test may still pretend to be another system there
_REALS = {"run": _proc.run, "which": _shutil.which, "popen": _proc.Popen}


@pytest.fixture
def loop_parts_empty():
    """A run of a loop is a new process: a test that runs keeper.tick or marks a part (fieldkit.hog.registry) asks for this,
    with `pytestmark = pytest.mark.usefixtures("loop_parts_empty")` (G19.159 part 3). It has a patcher of its own, so a
    test's monkeypatch.undo() cannot put the real tables back mid-test; at the end the real ones are back untouched and the
    leak guard (tests/conftest.py, after the fixtures) still sees any test that leaks without it. A test that asks for it must not
    patch these tables itself with the shared monkeypatch: that one is undone AFTER this fixture and would leave its own value."""
    from fieldkit.hog import registry
    mp = pytest.MonkeyPatch()
    for name in ("_PARTS", "_PART_KIDS", "_PART_STARTS", "_PART_MB", "_BILLED", "_WHAT_SEEN", "_PART_WHAT"):
        mp.setattr(registry, name, {})
    mp.setattr(registry, "_KIDS", {"job": None})   # Windows count_children() keeps its job handle here
    try:
        yield
    finally:
        mp.undo()


@pytest.fixture(autouse=True)
def _no_leaked_state_root():
    """A module first imported while a test patches settings.state_root gets the real one back (tests/_patchleak.py)."""
    import sys as _sys
    before = set(_sys.modules)
    yield
    if len(_sys.modules) != len(before):
        _patchleak.rebind(before, _real_state_root)
        _patchleak.rebind_run(before, _REALS)


def _stop_file_left(was_there, path=None):
    """-> True when the STOP file appeared during a test; it is removed, so the next test never meets it. A file that
    was there BEFORE the test is a person's own stop and is never touched."""
    path = path or _STOP_LEFT
    if was_there or not _os.path.exists(path):
        return False
    _os.remove(path)
    return True


def _stop_text(was_there, path=None):
    """-> what a STOP file that appeared during the test says: its time and its reason name the writer. '' otherwise."""
    if was_there:
        return ""
    try:
        with open(path or _STOP_LEFT, encoding="utf-8", errors="replace") as f:
            return f.read(300).strip()
    except OSError:
        return ""


@pytest.fixture(autouse=True)
def _no_stop_file_left():
    """A test that leaves the owner's STOP file behind fails by name (two looks at one file per test). A test of the
    stop gives the guard a STOP file of its own under tmp_path."""
    was_there = _os.path.exists(_STOP_LEFT)
    yield
    said = _stop_text(was_there)
    if _stop_file_left(was_there):
        pytest.fail("the owner's STOP file appeared while this test ran (`fieldkit autopilot stop` with no resume), "
                    "written by it or by a test running beside it: monkeypatch hardlines.STOP_FILE to a file under "
                    f"tmp_path, or resume before the test ends. The file is {_STOP_LEFT} and says: {said!r}")


@pytest.fixture(autouse=True)
def _no_real_cable():
    """A test (or a child it started) that tried to connect to a real cable peer fails, even if the code swallowed
    the ConnectionRefusedError (the Zero hook does: a far check-in never stalls a hook). The suite's own log: a test
    of the guard points FIELDKIT_BLOCKED_PEERS_LOG at its own file."""
    before = _refused_size()
    yield
    if _refused_size() > before:
        with open(_REFUSED_LOG, encoding="utf-8") as f:
            f.seek(before)
            pytest.fail("this test tried to reach the REAL cable: " + ", ".join(f.read().split()))


# No test has a terminal on stdin. 2026-12-10: on the GitHub Windows runner the inherited stdin is a console, so
# sys.stdin.isatty() was True and an owner prompt (mandate._typed_yes: input("Type yes")) waited until the shard's
# deadline: test_mandate and test_mandate_upkeep hung Windows shard 11 on every full-suite run (PRs 990, 1006, 1010).
# A test that needs a terminal or typed input sets its own stdin (monkeypatch runs after this fixture).
@pytest.fixture(autouse=True)
def _stdin_is_no_terminal(monkeypatch):
    import io
    import sys as _sys
    monkeypatch.setattr(_sys, "stdin", io.StringIO(""))
    yield


PROMPT_REACHED = "a test reached a REAL terminal prompt"


def _no_console_prompt(name):
    def refuse(*a, **k):
        pytest.fail(f"{PROMPT_REACHED} ({name}): it would wait forever on a runner with a console. Inject the gate's "
                    "isatty=/confirm=/ask= (or monkeypatch this reader) in the test (lessons-loop, ci-prompt-hang)")
    return refuse


# getpass and msvcrt read the console itself (Windows: msvcrt.getwch; Linux: /dev/tty), so the empty stdin above does
# not stop them. Any test that reaches one fails at once with its own stack, never a silent shard timeout. A test that
# means to type sets its own reader (monkeypatch runs after this fixture).
@pytest.fixture(autouse=True)
def _console_readers_refuse(monkeypatch):
    import getpass as _gp
    monkeypatch.setattr(_gp, "getpass", _no_console_prompt("getpass.getpass"))
    try:
        import msvcrt as _ms
    except ImportError:
        _ms = None
    for fn in ("getch", "getwch", "getche", "getwche"):
        if _ms is not None and hasattr(_ms, fn):
            monkeypatch.setattr(_ms, fn, _no_console_prompt("msvcrt." + fn))
    yield


# A test never starts the real machine governor (keeper.refusal would spawn it), the build guard's own tests included;
# tests of the keeper are marked `real_keeper` and inject their own spawn and lease folder.
@pytest.fixture(autouse=True)
def _no_real_keeper(request, monkeypatch):
    if not request.node.get_closest_marker("real_keeper"):
        from fieldkit.thermal import keeper
        monkeypatch.setattr(keeper, "refusal", lambda *a, **k: "")
    yield


# Tests never load the CPU or depend on the real fan control: the build guard (fan check + governor) is replaced by a
# no-op for every test, except tests marked `real_build_guard`, which test the guard itself on fake status files.
# There is deliberately NO runtime switch to skip the guard (2026-10-13: fail closed; an agent could flip a switch).
@pytest.fixture(autouse=True)
def _no_real_build_guard(request, monkeypatch):
    if request.node.get_closest_marker("real_build_guard"):
        yield
        return
    import contextlib
    from fieldkit.thermal import buildguard

    @contextlib.contextmanager
    def _noop(*a, **k):
        yield None
    monkeypatch.setattr(buildguard, "guard", _noop)
    monkeypatch.setattr(buildguard, "fan_check", lambda *a, **k: (True, "fan check: test (no real fan)"))
    yield


# P9 f: tests never ask the real `claude` CLI whether it is logged in (a logged-out machine would turn every task
# start into `waiting-auth`); tests of the login check itself are marked `real_modelauth` and inject their runner.
@pytest.fixture(autouse=True)
def _no_real_modelauth(request, monkeypatch):
    if not request.node.get_closest_marker("real_modelauth"):
        from fieldkit.lifecycle import modelauth
        monkeypatch.setattr(modelauth, "check", lambda *a, **k: {"ok": True, "why": "test", "fix": "",
                                                                  "cached": True})
        monkeypatch.setattr(modelauth, "mark_failed", lambda *a, **k: None)
    yield


def pytest_configure(config):
    if not hasattr(config, "workerinput"):           # once, before the xdist workers start
        from fieldkit.core import generated
        generated.build_here()                       # cmdtree.json and friends are built, not committed (G4)
    config.addinivalue_line("markers", "real_modelauth: run the real claude login check on an injected runner")
    config.addinivalue_line("markers", "real_build_guard: run the real build guard (fan check) on fake inputs")
    config.addinivalue_line("markers", "serial: touches a machine-wide resource (port, registry, real repo); under xdist "
                                       "every serial test runs on one worker")
    config.addinivalue_line("markers", "opens_window(reason): the window guard lets this test open a console window; CI only")
    config.addinivalue_line("markers", "leaks_ok(reason): the leak guard lets this test leave something behind; the reason is mandatory")
    config.addinivalue_line("markers", "real_keeper: the real keeper.refusal (tests of the thermal keeper)")
    config.addinivalue_line("markers", "needs_console: skipped where the process has no console (a hidden or headless job)")


_SERIAL_SIGNS = ("serve_forever", "HTTPServer", "socket.socket", "winreg", ".bind((", "create_server")


def pytest_collection_modifyitems(config, items):
    """C7: under xdist (-n, --dist loadgroup) tests marked `serial`, and modules that open ports or touch the registry,
    share one xdist group, so they run one after another on one worker. Without xdist this changes nothing."""
    cache = {}
    for item in items:
        path = str(item.fspath)
        if path not in cache:
            try:
                text = open(path, encoding="utf-8", errors="replace").read()
            except OSError:
                text = ""
            cache[path] = any(sign in text for sign in _SERIAL_SIGNS)
        if cache[path] or item.get_closest_marker("serial"):
            item.add_marker(pytest.mark.xdist_group("serial"))
    _skip_reused_nodes(config, items)
    _skip_without_console(items)


def _has_console():
    """G19.162: Windows only; `CONIN$` opens when this process has a console. Elsewhere a terminal is not a console."""
    if sys.platform != "win32":
        return True
    try:
        open("CONIN$").close()
        return True
    except OSError:
        return False


def _skip_without_console(items):
    marked = [i for i in items if i.get_closest_marker("needs_console")]
    if marked and not _has_console():
        for item in marked:
            item.add_marker(pytest.mark.skip(reason=f"no console here (hidden or headless job): {item.name}"))


_NODES = {"passed": set(), "failed": set(), "skipped_by_receipt": 0, "planned": set(), "ran": set()}


def _skip_reused_nodes(config, items):
    """C5: FIELDKIT_SKIP_NODES names a JSON list of node ids whose pass is already recorded for the same covered files;
    they are deselected (a file, not the command line, so thousands of ids fit on Windows)."""
    path = os.environ.get("FIELDKIT_SKIP_NODES")
    if not path or not os.path.isfile(path):
        return
    try:
        skip = set(json.load(open(path, encoding="utf-8")))
    except (OSError, ValueError):
        return
    dropped = [item for item in items if item.nodeid in skip]
    if dropped:
        items[:] = [item for item in items if item.nodeid not in skip]
        config.hook.pytest_deselected(items=dropped)
        _NODES["skipped_by_receipt"] += len(dropped)


def pytest_collection_finish(session):
    """G15.40: the test ids this run PLANS. Under xdist the workers collect, so the hook below takes their list."""
    if not hasattr(session.config, "workerinput"):
        _NODES["planned"].update(item.nodeid for item in session.items)


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_node_collection_finished(node, ids):
    _NODES["planned"].update(ids)


_NODES_FLUSHED = [0.0]


def _write_nodes():
    """The node record on disk: written at the end and, G12.4, every 15 s while running, so a run that a newer push
    cancels still leaves the tests that passed (the next push reuses them). Atomic: a kill never leaves half a file."""
    out = os.environ.get("FIELDKIT_NODES_OUT")
    if not out or os.environ.get("PYTEST_XDIST_WORKER"):      # an xdist worker never writes: the controller owns the file
        return
    passed = sorted(_NODES["passed"] - _NODES["failed"])
    try:
        with open(out + ".part", "w", encoding="utf-8") as handle:
            json.dump({"passed": passed, "failed": sorted(_NODES["failed"]), "planned": len(_NODES["planned"]),
                       "not_run": sorted(_NODES["planned"] - _NODES["ran"]),
                       "skipped_by_receipt": _NODES["skipped_by_receipt"]}, handle)
        os.replace(out + ".part", out)
    except OSError:
        pass


def pytest_runtest_logreport(report):
    """C5: the controller process records which node ids passed and failed (workers report to it under xdist)."""
    _NODES["ran"].add(report.nodeid)                # passed, failed or skipped: pytest reached it
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        if report.outcome == "passed":
            _NODES["passed"].add(report.nodeid)
        elif report.outcome == "failed" or report.when == "setup":
            _NODES["failed"].add(report.nodeid)
    if os.environ.get("FIELDKIT_NODES_OUT") and time.monotonic() - _NODES_FLUSHED[0] >= 15:
        _NODES_FLUSHED[0] = time.monotonic()
        _write_nodes()


def pytest_sessionfinish(session, exitstatus):
    if not hasattr(session.config, "workerinput"):
        _write_nodes()


# ============================================================================
# THE SUITE SAYS WHAT IT IS DOING, OUT LOUD
# ============================================================================
# 2026-10-13. The suite already spoke, but it said "test, a test", which is
# ambiguous enough that the owner asked what it was for. His call: keep the
# voice, because an eight-minute run that announces itself keeps you honest,
# but make it say the actual thing. Funny AND informative, in that order of
# difficulty.
#
# So instead of stray words from individual tests, the SESSION speaks: once at
# the start with the real count, once at the end with the real result. That is
# the genuinely useful bit, because a long run finishing is exactly the moment
# you are not looking at the terminal.
#
# OFF BY DEFAULT. Somebody cloning this repo should not have their computer
# start talking at them, and a build server should never talk at all. Opt in
# with FIELDKIT_VOICE_TESTS=1.
import random as _random

_VOICE_TESTS = "FIELDKIT_VOICE_TESTS"


def _voice_tests_on():
    return _os.environ.get(_VOICE_TESTS, "").strip() not in ("", "0", "false", "no")


# No single test makes a sound either (2026-10-16: on Windows a test reached System.Speech and told the owner "the
# laptop is offline" while it was online). Silent still resolves the voice and returns "spoken", so the tests check
# the same path. A test that pops it to fake the runner is fine: it restores it.
if not _voice_tests_on():
    _os.environ["FIELDKIT_VOICE_SILENT"] = "1"


def _announce(text):
    """Say it, and never let the voice break the test run."""
    try:
        from fieldkit.buildh import herald
        herald.say(text)
    except Exception:
        pass


# KEEP EVERY LINE SHORT.
#
# 2026-10-13, the owner, listening to it: "on long sentences the voice gets a
# bit weird and hard to understand". He was right, and the measurement agrees:
# the worst line was 88 characters with a four-digit number read out longhand
# in the middle of it, so by the time the sentence ended the number was gone.
#
# A spoken line is not a written one. It has no punctuation you can see, no
# second reading, and no scrollback. So: one clause, the number early, and
# nothing after the full stop that matters. SPOKEN_LIMIT is enforced by a test.
#
# AND NO HOMOPHONES. A spoken line has no SPELLING either, which is a separate
# trap. An earlier test sentence said "the full Fieldkit suite" and the owner
# heard "the full Fieldkit sweet" — because that is correct English. "Suite" is
# pronounced identically to "sweet", so the synthesiser was right and the WORD
# was wrong. Nothing here says "suite", and "Reality won again" became "wins"
# because "won" and "one" are indistinguishable in a line full of numbers.
SPOKEN_LIMIT = 60

_STARTING = [
    "Running {n} tests. Put the kettle on.",
    "{n} tests. Let us find out what I broke.",
    "{n} tests, starting now.",
    "{n} tests. Gorilla science begins.",
]
_ALL_PASSED = [
    "All {p} passed. Gorilla science has occurred.",
    "{p} passed. Nothing failed.",
    "{p} passed, zero failures. Suspicious.",
    "Finished clean. {p} passed.",
]
_SOME_FAILED = [
    "{f} failed, out of {t}. Check the output.",
    "{f} failed, out of {t}. Reality wins again.",
    "Bad news. {f} failed, out of {t}.",
]


def pytest_report_header(config):
    if _voice_tests_on():
        return f"voice: on ({_VOICE_TESTS}=1); the suite will say when it finishes"
    return None


def pytest_collection_finish(session):
    if _voice_tests_on() and len(session.items) > 50:   # not for a single-file run
        _announce(_random.choice(_STARTING).format(n=len(session.items)))


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    if not _voice_tests_on():
        return
    stats = terminalreporter.stats
    passed = len(stats.get("passed", []))
    failed = len(stats.get("failed", [])) + len(stats.get("error", []))
    total = passed + failed + len(stats.get("skipped", []))
    if total <= 50:
        return
    line = (_random.choice(_SOME_FAILED).format(f=failed, t=total) if failed
            else _random.choice(_ALL_PASSED).format(p=passed))
    _announce(line)


# Tests never put a UAC prompt or an admin window on the owner's screen (2026-10-18: three leak-gate tests started
# the real elevated packet helper twice; six "Administrator: Windows PowerShell" windows were left open). A test that
# injects its own runner still exercises the helper.
@pytest.fixture(autouse=True)
def _own_admission_gate(tmp_path_factory, monkeypatch):
    # stage O4 (fieldkit/admission.py): a test never takes or reads a slot of this computer's real gate, and a suite
    # run inside the pre-commit's slot (FIELDKIT_ADMITTED inherited) still exercises the gate, not the nested pass
    monkeypatch.setenv("FIELDKIT_ADMISSION_HOME", str(tmp_path_factory.mktemp("admission")))
    monkeypatch.delenv("FIELDKIT_ADMITTED", raising=False)
    monkeypatch.delenv("FIELDKIT_ADMITTED_UNIT", raising=False)
    yield


@pytest.fixture(autouse=True)
def _no_real_elevation(monkeypatch):
    import subprocess
    from fieldkit.leakgate import sensors
    real_start = sensors.ElevatedPktmon.start

    def start(self, *a, **k):
        if self.runner is subprocess.run:
            raise RuntimeError("tests never elevate: inject a runner")
        return real_start(self, *a, **k)
    monkeypatch.setattr(sensors.ElevatedPktmon, "start", start)
    yield


# Tests never stop a real process (2026-10-18: the leak gate quiets the machine at start; its tests run the real
# gate): the stop and the holder are no-ops unless a test hands quiet its own fake psutil.
@pytest.fixture(autouse=True)
def _no_real_quiet(monkeypatch):
    from fieldkit.autopilot import quiet
    real_stop = quiet.stop

    def stop(rows, psutil=None, say=print):
        return real_stop(rows, psutil, say) if psutil is not None else []
    monkeypatch.setattr(quiet, "stop", stop)
    monkeypatch.setattr(quiet, "noisy", lambda *a, **k: [] if not k.get("psutil") and not a else _real_noisy(*a, **k))
    monkeypatch.setattr(quiet, "start_holder", lambda pid, log: 0)
    yield


from fieldkit.autopilot.quiet import noisy as _real_noisy  # noqa: E402


# Liveness beacons a test's supervisor writes go to the test's own folder, never the checkout's state/liveness (where
# the real `fieldkit liveness check --act` would read them).
@pytest.fixture(autouse=True)
def _own_liveness_dir(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIVENESS_DIR", str(tmp_path_factory.mktemp("liveness")))
    yield
    from fieldkit.core import liveness
    liveness._CURRENT = None


# Tests never inherit the autopilot marker (2026-10-26: a commit made from inside an autopilot session refused 8
# goal/peers-link tests that CI passes, because FIELDKIT_AUTOPILOT=1 leaked in). A test of the autopilot refusal sets
# it itself with monkeypatch.setenv.
@pytest.fixture(autouse=True)
def _no_inherited_autopilot(monkeypatch):
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    yield


# Tests see one fixed machine tag, never this computer's (fieldkit/peers/machine.py reads the real household file
# and the hardware otherwise). A test of the tag itself sets machine._CURRENT = None and its own FIELDKIT_LINK_HOME.
@pytest.fixture(autouse=True)
def _fixed_machine_tag(tmp_path_factory, monkeypatch):
    from fieldkit.peers import machine
    monkeypatch.setattr(machine, "_CURRENT", "[TEST-LNX]")
    said = tmp_path_factory.mktemp("said-machine")
    monkeypatch.setattr(machine, "_said_dir", lambda: said)
    yield


# Tests never write the owner's real inbox (2026-10-27: a refused job is an inbox row on the refusing device, and the
# job protocol's refusal tests would have filed theirs in ~/.fieldkit/autopilot/inbox). A test may set its own.
@pytest.fixture(autouse=True)
def _no_real_inbox(tmp_path, monkeypatch):
    from fieldkit.autopilot import inbox
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "test-inbox")
    yield


# The plan line (fieldkit plan next) is saved to state/plan-next.json by zero, the handovers and the plan command:
# a test writes it to its own folder, never the checkout's state/ (2026-10-28).
@pytest.fixture(autouse=True)
def _plan_state_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_PLAN_STATE", str(tmp_path / "plan-next.json"))
    yield


# The room hook records what it showed a session (room-cursors/*.said.json, O2): a test records it in its own folder,
# never the checkout's state/ (2026-10-28: a test's said-file in the real state/ made the next run see nothing new).
@pytest.fixture(autouse=True)
def _room_in_tmp(tmp_path, monkeypatch):
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room-state")
    # the ear line (I-27) depends on whether THIS computer's household and ears exist: off in tests, except its test
    monkeypatch.setattr(room, "_ear", lambda call, event: "")
    # the parked-ideas line depends on the checkout's real state/ideas: off in tests, except the test of it
    monkeypatch.setattr(room, "_ideas", lambda call, event, ctx: ctx)
    yield


# Every job gets its own git worktree (lifecycle/worktrees.py, 2026-10-28). A test never adds or removes a worktree of
# the checkout it runs in: tasks start in place, and reap sees nothing. tests/test_lessons_to_tools.py imports the
# real functions before this runs and gives them a repository of its own.
@pytest.fixture(autouse=True)
def _no_real_worktrees(monkeypatch):
    from fieldkit.lifecycle import worktrees
    monkeypatch.setattr(worktrees, "make", lambda repo, name, **k: (None, "tests: in place"))
    monkeypatch.setattr(worktrees, "reap", lambda repo, **k: {"removed": [], "kept": []})
    yield


# P9 (fieldkit pycache): a test never spawns a detached compile of a worktree or writes the bytecode .pth into the
# real site-packages. tests/test_pycache.py imports the real functions before this runs.
@pytest.fixture(autouse=True)
def _no_real_pycache_side_effects(monkeypatch):
    from fieldkit.pycache import core
    monkeypatch.setattr(core, "warm_background", lambda path: False)
    monkeypatch.setattr(core, "ensure_pth", lambda: True)
    yield


# Tests never write the real task ledger (2026-11-10: two "[TEST-LNX] PLAN ITEM: P23" rows reached
# state/lifecycle/tasks.jsonl from tasks.start in a test and showed as started jobs). A test may set its own.
@pytest.fixture(autouse=True)
def _isolated_lifecycle(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path_factory.mktemp("lifecycle")))
    # I-56: the owner's signed model policy on a developer's computer never decides a test's model guard
    monkeypatch.setenv("FIELDKIT_MODEL_POLICY_DIR", str(tmp_path_factory.mktemp("modelpolicy")))
    # no test fetches the ready program of a release (29 MB), nor finds the one this person has (desk/auditbin.py)
    monkeypatch.setenv("FIELDKIT_READY_DIR", str(tmp_path_factory.getbasetemp() / "ready-programs"))
    monkeypatch.setenv("FIELDKIT_RELEASES_URL", (tmp_path_factory.getbasetemp() / "no-release.json").as_uri())
    _ledger = tmp_path_factory.mktemp("agentledger") / "agent-ledger.jsonl"
    from fieldkit.lifecycle import modelpolicy as _mp
    monkeypatch.setattr(_mp, "_agent_ledger", lambda: _ledger)
    yield


# A test that runs an emerge Runner must not switch the real capture on (hooks in ~/.claude); tests of the loop itself
# call fieldkit.capture.loop with a sandbox store and home (tests/capture/test_loop.py).
_os.environ["FIELDKIT_EMERGE_NO_CAPTURE"] = "1"
_os.environ["FIELDKIT_CAPTURE_NO_CLEANSLATE"] = "1"      # P40: a test never runs the real wipe gate

# I-04: auto-accept is ON by default (fieldkit/lifecycle/autoaccept.yaml), and its reviewer is a real model command.
# Tests never start a model and never write the real lifecycle ledger: every test sees auto-accept OFF (the owner
# path the older tests prove) unless it points FIELDKIT_AUTOACCEPT_POLICY at its own policy.
_aa_dir = _tempfile.mkdtemp(prefix="fieldkit-test-autoaccept-")
_os.environ["FIELDKIT_AUTOACCEPT_POLICY"] = _os.path.join(_aa_dir, "off.yaml")
with open(_os.environ["FIELDKIT_AUTOACCEPT_POLICY"], "w", encoding="utf-8") as _f:
    _f.write("auto_accept:\n  enabled: false\n")
_os.environ["FIELDKIT_REVIEWER_CMD"] = '["false"]'
# Never a real passphrase prompt or desktop dialog from a test (Zero order M-1d6f4489): the owner proof asks nobody.
_os.environ["FIELDKIT_OWNERPROOF_ASK"] = "off"
_os.environ["FIELDKIT_ONESTART"] = "off"          # P9: no start check (claude CLI probe, dialog) from a test


@pytest.fixture(autouse=True)
def _release_gate_sees_no_release(monkeypatch):
    """One release per batch (fieldkit/method/releasegate.py) asks GitHub for the last release; no test may reach it.
    tests/test_releasegate.py passes `last=` to guard() itself."""
    from fieldkit.method import releasegate
    monkeypatch.setattr(releasegate, "_gh_last", lambda slug: None)
    monkeypatch.setattr(releasegate, "_gh_published", lambda slug: [])


@pytest.fixture(autouse=True)
def _no_real_gh_proof(monkeypatch):
    """strikes.default_proof asks GitHub for main's CI runs; a test never reaches gh (it gets no extra evidence)."""
    from fieldkit.method import strikes
    monkeypatch.setattr(strikes, "default_proof", lambda *a, **k: None)
    yield


# No test runs a real ACTING leaks sweep (P28, fieldkit/hog/leaks.py): the SessionStart hook, the preflight and the
# prompt hook's schedule-stale pass call hog._leaks_act, which would stop real processes on the test machine. A test
# of that wiring replaces it with its own fake (monkeypatch.setattr(hog, "_leaks_act", ...)).
@pytest.fixture(autouse=True)
def _no_real_leaks_sweep(monkeypatch):
    import fieldkit.hog as _hog
    monkeypatch.setattr(_hog, "_leaks_act", lambda cfg=None: None)
    yield
# G15.7: mutate's pending-restore journal is shared by every process; one worker's recover() put back the file another
# worker was mutating, so autoadopt's proofs saw no swap and main went red (2026-12-14). One journal per test process.
_os.environ["FIELDKIT_MUTATE_JOURNAL"] = _tempfile.mkdtemp(prefix="fieldkit-test-mutate-journal-")
_os.environ["FIELDKIT_GHNOW_DIR"] = _tempfile.mkdtemp(prefix="fieldkit-test-ghnow-")   # no test reads a real cache


# LEAK GUARD (owner order 2026-12-12, fieldkit/method/leakguard.py): after the test AND its fixtures are gone, what the
# test left behind (timer/thread, child process, environment, folder, signal handler) fails THAT test, by name. A
# harmless leak needs `@pytest.mark.leaks_ok("reason")`; no other allow-list.
# WINDOW GUARD (owner 2026-12-24): a test that opens a console window fails by name. On a person's computer such a window
# takes the keyboard while they type. A test that needs a real console starts it with SW_HIDE (tests/test_fk_console.py).
_WINDOWS = []


def _classic_console():
    """GitHub's machine only: the classic console hosts new windows. Windows Terminal is the default there, its window
    belongs to WindowsTerminal.exe, and no parent of that program says which test opened it (measured 2026-12-24)."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Console\\%%Startup") as key:
        for name in ("DelegationConsole", "DelegationTerminal"):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, "{B23D10C0-E52E-411E-9D5B-C09FDF709C7D}")


def _window_guard():
    if sys.platform == "win32" and not _WINDOWS:
        import functools
        from fieldkit.hog import flash
        if os.environ.get("GITHUB_ACTIONS"):
            _classic_console()
        _WINDOWS.append(flash.Guard(os.getpid(), lambda pid: None, watcher=functools.partial(flash.watch, every=0.05)).__enter__())
    return _WINDOWS[0].events if _WINDOWS else []


@pytest.fixture
def windows_of_others():
    """-> the last windows the guard saw and did not trace to this test process."""
    return lambda: list(_WINDOWS[0].others) if _WINDOWS else []


# STOP GUARD (2026-12-27, G19.206, fieldkit/method/stopguard.py): from here on this process can stop only a program
# that started after the run began. A made-up program list that missed one reader let a test stop every program of
# the CI user, the GitHub runner included, each night the audit broke the line that protects them.
from fieldkit.method import stopguard as _stopguard  # noqa: E402
_stopguard.install()


def _hidden_console():
    """Before every test on Windows: this process has a console its children share. A run started without one, or whose
    console a test took away, opened a window for each program a later test started by itself (2026-12-24, one test in
    a run of the whole suite)."""
    if sys.platform == "win32":
        from fieldkit import proc
        proc._shared_console()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item):
    from fieldkit.method import leakguard
    _hidden_console()
    item.stash[_WINDOW_KEY] = len(_window_guard())
    item.stash[_LEAK_KEY] = leakguard.snapshot()
    from fieldkit.method import restrace
    if restrace.enabled():
        item.stash[_RES_KEY] = restrace.sample()
    return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item, nextitem):
    result = yield
    refused = _stopguard.take()
    if refused:
        pytest.fail(_stopguard.report(item.nodeid, refused), pytrace=False)
    from fieldkit.method import leakguard, restrace
    held = item.stash.get(_RES_KEY, None)
    if held is not None and os.environ.get("RUNNER_TEMP"):
        restrace.append(Path(os.environ["RUNNER_TEMP"]) / restrace.FILE, item.nodeid, held, restrace.sample())
    opened = _window_guard()[item.stash.get(_WINDOW_KEY, 0):]
    if opened and item.get_closest_marker("opens_window") is None:
        pytest.fail(f"{item.nodeid} opened {len(opened)} console window(s) on the screen; start the program with fieldkit.proc:\n"
                    + "\n".join("  " + " <- ".join((r["cmd"] or r["name"])[:120] for r in e["chain"][:3]) for e in opened), pytrace=False)
    before = item.stash.get(_LEAK_KEY, None)
    if before is not None and item.get_closest_marker("leaks_ok") is None:
        found = leakguard.leaks(before)
        if found:
            pytest.fail(leakguard.report(item.nodeid, found), pytrace=False)
    return result


_LEAK_KEY = pytest.StashKey()
_WINDOW_KEY = pytest.StashKey()
_RES_KEY = pytest.StashKey()


@pytest.fixture
def windows_opened():
    """-> the console windows this test process has opened on the screen so far."""
    return _window_guard


@pytest.fixture
def env_restored(monkeypatch):
    """`env_restored("A", "B")`: the code under test may set these variables itself (a product that writes os.environ for
    its own process); they are put back (or removed) when the test ends. monkeypatch.delenv alone does nothing for a
    variable that is absent now, so this sets then deletes: the undo then knows the first state."""
    def keep(*names):
        for n in names:
            monkeypatch.setenv(n, "")
            monkeypatch.delenv(n)
    return keep


@pytest.fixture(autouse=True)
def _goal_worker_pool_closed():
    """The goal supervisor keeps ONE process-wide thread pool (fieldkit/autopilot/goal.py `_pool`), by design. Its idle
    threads would outlive every test that started a job; closing it after each test is the test's share of the
    cleanup (the next test that needs it makes a new one). Looks the module up without importing it."""
    yield
    import sys
    mod = sys.modules.get("fieldkit.autopilot.goal")
    pool = getattr(mod, "_POOL", None)
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)
        mod._POOL = None


# 2026-12-16: the ship journal (G15.42) defaulted to the checkout's state/ship-journal.jsonl, so one ship test's
# unfinished "pr-send" record made the next test skip `gh pr create` (main red, windows shard 9, test_ship_auto). Every
# test gets its own journal; a test of the default path deletes this variable itself.
@pytest.fixture(autouse=True)
def _own_ship_journal(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("FIELDKIT_SHIP_JOURNAL", str(tmp_path_factory.mktemp("shipjournal") / "ship-journal.jsonl"))



@pytest.fixture(autouse=True)
def _code_counts_as_current(request, monkeypatch):
    """Test trees are no real checkout, so fieldkit.core.installed.running_behind would call every test's code "old"
    and fk review would refuse to run approved commands. The check itself is tested in test_installed*.py."""
    if request.module.__name__.rsplit(".", 1)[-1].startswith("test_installed"):
        return
    from fieldkit.core import installed
    monkeypatch.setattr(installed, "running_behind", lambda *a, **k: "")


# G18.41 (2026-12-22): a test that wrote skills or agent files into the worker's real home folder made the next
# test's room line show 44 skills (tests/test_plan.py failed in every whole run on Windows). Every test gets a home
# folder of its own: HOME and USERPROFILE point at an empty temp folder for that test only.
@pytest.fixture(autouse=True)
def _own_home_folder(monkeypatch, tmp_path_factory):
    # The Rust tools live under the real home: without these, rustup in a child finds no toolchain
    # (tests/test_tidy_proof.py builds with cargo).
    for var, folder in (("RUSTUP_HOME", ".rustup"), ("CARGO_HOME", ".cargo")):
        monkeypatch.setenv(var, os.environ.get(var) or os.path.join(os.path.expanduser("~"), folder))
    # So does the proof of this computer's heat sensor: without it every guarded command of a test waited up to 10 minutes
    # for an idle moment and then loaded every core to prove the sensor again (2026-12-24, one proof run of 30 minutes).
    monkeypatch.setenv("FIELDKIT_THERMAL_PROOF", os.environ.get("FIELDKIT_THERMAL_PROOF")
                       or os.path.join(os.path.expanduser("~"), ".fieldkit", "thermal-proof.json"))
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    yield home
