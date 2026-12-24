"""One local reader for automatic station subscriptions. The unread ledger remains a separate consumer."""
import json
import os
import time

from .. import admission
from . import link, link_relay as relay


def root():
    return link.home() / "ears" / "service"


def owner(station):
    """Return only the owner of an active service lock, never a stale heartbeat."""
    for row in admission.holders(root()):
        if row.get("pid"):
            return {"pid": int(row["pid"]), "log": str(relay.ear_log(station))}
    return None


def ensure(station):
    """Only an explicit check-in can bootstrap the shared fallback when no managed reader runs."""
    running = owner(station)
    if running:
        return running
    starter = admission.try_take(1, kind="ear", label="startup", root=root() / "launch")
    if starter is None:
        return owner(station)
    try:
        running = owner(station)
        if running:
            return running
        from . import ear_keep
        previous = ear_keep.state().get("pid")
        if previous and ear_keep._pid_alive(int(previous)):
            return None  # A live older service has no shared lock. Leave it intact.
        marker = root() / "starting.json"
        try:
            pid = int(json.loads(marker.read_text(encoding="utf-8"))["pid"])
        except (KeyError, OSError, ValueError, TypeError):
            pid = None
        if pid and ear_keep._pid_alive(pid):
            return None
        result = relay.start_ear(station, shared=True)
        if result:
            marker.write_text(json.dumps({"pid": result["pid"]}), encoding="utf-8")
        return result
    finally:
        starter.release()


def _write(station, lines):
    with relay.ear_log(station).open("a", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")
        f.flush()
        os.fsync(f.fileno())


def _wanted(stations):
    """-> {station: offset} of the sessions of this computer that asked for a listener and may still read it."""
    from ..zero import net
    here = net.machine()
    out = {s: r for s, r in stations.items() if "ear_since" in r and not r.get("off")
           and net.machine_of(s) in (None, "", here)}
    gone = net.gone_stations(out, time.time())           # nobody reads it; a check-in brings it back where it stopped
    return {s: r["ear_since"] for s, r in out.items() if s not in gone}


class Reader:
    """Keep one kernel claim per subscribed station, including during supervision."""

    def __init__(self):
        self.active = {}
        self.stamp = None
        self.held = False
        self.next_wake = 0
        self.inbox_stamp = None

    def _drop(self, station):
        slot, _ = self.active.pop(station)
        try:
            state = relay.ear_read(station)
            if state.get("pid") == os.getpid():
                state.pop("pid", None)
                relay._ear_write(station, state)
        finally:
            slot.release()

    def close(self):
        for station in list(self.active):
            try:
                self._drop(station)
            except OSError:
                pass
        if self.held:
            try:
                if relay.pid_path().read_text().strip() == str(os.getpid()):
                    relay.pid_path().unlink()
            except OSError:
                pass
            self.held = False

    def reconcile(self):
        from ..zero import net
        path = net.coord() / "net-stations.json"
        if not path.is_file():
            return
        stat = path.stat()
        stamp = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if stamp == self.stamp:
            return
        # A torn registry cannot authorize closing a subscription.
        stations = json.loads(path.read_text(encoding="utf-8"))["stations"]
        wanted = _wanted(stations)
        for station in self.active.keys() - wanted.keys():
            self._drop(station)
        for station in wanted.keys() - self.active.keys():
            slot = admission.try_take(1, kind="ear", label=station,
                                      root=link.home() / "ears" / "owners" / relay._safe(station))
            if slot is None:
                continue
            try:
                d = relay.ear_read(station)
                if d.get("station", station) != station or relay.ear_state(station)["state"] == "running":
                    continue
                off = int(d["off"] if d.get("off") is not None else wanted[station])
                d.update(station=station, pid=os.getpid(), off=off, started=time.strftime("%Y-%m-%d %H:%M:%S"))
                if relay._ear_write(station, d):
                    self.active[station] = slot, d
            finally:
                if station not in self.active:
                    slot.release()
        self.stamp = stamp if self.active.keys() == wanted.keys() else None
        if not self.active:
            self.close()

    def deliver(self):
        """Read one bounded chunk, keep a partial tail and advance only successfully written recipients."""
        from ..zero import channels, net
        if not self.active:
            return
        size = net.log_size()
        offsets = {s: d["off"] if d["off"] <= size else 0 for s, (_, d) in self.active.items()}
        start = min(offsets.values())
        if start == size:
            return
        routes, pending = {}, {}
        for station in offsets:
            for key in {station, station.rsplit("@", 1)[0]}:
                routes.setdefault(key, []).append(station)
        end = start
        n = net.load_net()
        with net.log_path().open("rb") as f:
            f.seek(start)
            while end < size and end - start < 256 * 1024:
                raw = f.readline()
                if not raw.endswith(b"\n"):
                    break
                end += len(raw)
                try:
                    e = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(e, dict) or not isinstance(e.get("to"), str):
                    continue
                to = e["to"]
                targets = offsets if to == "*" else routes.get(to, ())
                line = None
                for station in targets:
                    if end > offsets[station] and net._addressed(e, station):
                        if line is None:
                            line = channels.human(e, n)
                        pending.setdefault(station, []).append(line)
        for station, (slot, state) in self.active.items():
            if end <= offsets[station]:
                continue
            d = dict(state, off=end)
            try:
                if station in pending:
                    _write(station, pending[station])
                    d["heard_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                    if not relay._ear_write(station, d):
                        continue
                # Unrelated traffic can be safely replayed on restart without a disk write per station.
                self.active[station] = slot, d
            except OSError:
                continue

    def tick(self):
        from . import ear_wake
        self.reconcile()
        if not self.active:
            return
        first = min(self.active)
        self.held = relay._hold_relay(relay.local_peers.pid_alive)
        inbox = link.home() / "inbox"
        stamp = inbox.stat().st_mtime_ns if inbox.is_dir() else 0
        if self.held and (stamp != self.inbox_stamp or time.monotonic() >= self.next_wake):
            relay.ingest_net()
            plain = relay._plain_new()
            if plain:
                _write(first, link.fenced(plain))
            self.inbox_stamp = stamp
        self.deliver()
        if time.monotonic() >= self.next_wake:
            self.next_wake = time.monotonic() + ear_wake.WAKE_EVERY_S
            for w in ear_wake.run():
                _write(first, ["WAKE SENT to Zero: " + ear_wake.wake_text(w)])
