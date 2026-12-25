"""`fieldkit find --start ID`: do what was found, for a person at a keyboard. One question per missing detail, in the
language of the screens. What may be started, and what is asked, is data (`start` in goals.yaml).

The tool runs through agent.run, with its guards. Something that changes files is shown first and done only after a
person at a real terminal wrote the word for yes: choosing it, pressing Enter or leaving changes nothing."""
from __future__ import annotations

from fieldkit import asking
import os
import re
import sys
import textwrap
import warnings
from pathlib import Path

from fieldkit.desk import findlist

SAY = {"file": "Which file? Type where it is (or drag it into this window), then press Enter. Press Enter alone to go back.",
       "folder": "Which folder? Type where it is (or drag it into this window), then press Enter. Press Enter alone to go back.",
       "where": "Where should it look?\n  1. Downloads\n  2. Documents\n  3. Pictures\n  4. A folder I write\n"
                "  5. The whole drive (long, and it makes the computer hot)\nType a number, then press Enter. Press Enter alone to go back.",
       "words": "Which words? Type them, then press Enter. Press Enter alone to go back.", "address": "Which web address? Type it, then press Enter. Press Enter alone to go back.",
       "gone": "I cannot find that. Look at the name again.", "wait": "One moment...",
       "would": "This is what would happen. Nothing has changed yet.", "yesword": "yes",
       "sure": "To do it, write: {typed}. Press Enter to change nothing.", "kept": "Nothing was changed.",
       "done": "Done.", "final": "This cannot be undone.", "undohint": "Changed your mind? Type 9 to undo.", "failed": "It did not work.", "heat": "The processor is at {found} degrees.",
       "fan": "The fan turns at {found} RPM.",
       "nofan": "Fan speed: this computer does not report it.",
       "cool": "That is normal.", "hot": "That is hot. Close big programs, and check that the air can get in and out.",
       "busy": "These programs use the most now. The last number is memory:",
       "bin": "This would go to the recycle bin. You can bring it back from there:",
       "wnone": "I could not find a Wi-Fi card in this computer.", "woff": "Wi-Fi is switched off. Switch it on.",
       "wnot": "Wi-Fi is on, but not connected to any network.", "wconn": "Wi-Fi is connected to: {found}",
       "wgood": "The signal is good: {found}%.", "wweak": "The signal is weak: {found}%. Move closer to the router.",
       "wnet": "The internet answers.",
       "wnonet": "The internet does not answer. Switch the router off, wait a minute, switch it on.",
       "wsafe": "Nothing was changed. No password was read.", "english": ""}
AUTO_S = 60     # seconds a tool shown from its page may run: one that never ends is stopped, not waited on
WEAK = 55       # per cent of signal: below this, calls and videos start to stop
HOT = 85        # degrees: above this a laptop slows itself down soon
LINES = 60


def fit(text: str) -> str:
    """Lines no wider than the person's window, broken between words (FIELDKIT_WIDTH, set where the screens start)."""
    wide = os.environ.get("FIELDKIT_WIDTH", "")
    width = int(wide) if wide.isdigit() else 0
    if width < 20:
        return text
    return "\n".join(textwrap.fill(line, width, subsequent_indent=" " * re.match(r"\s*(\d+\. )?", line).end(),
                                   break_long_words=False, break_on_hyphens=False) if len(line) > width else line
                     for line in text.split("\n"))


def tell(*parts, **options) -> None:
    print(fit(" ".join(str(part) for part in parts)), **options)


def person() -> bool:
    from fieldkit.capture.cleanslate import real_terminal
    return real_terminal()


def starts() -> dict:
    return findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml").get("start") or {}


def detail(kind: str, say: dict, ask) -> str | None:
    """One answer, or None to go back. A file or folder has to be there."""
    if kind == "where":
        return where(say, ask)
    while True:
        typed = ask(fit(say[kind]) + "\n> ").strip().strip("\"'").strip()
        if not typed:
            return None                                   # never a default that touches everything
        if kind not in ("file", "folder"):
            return typed
        path = Path(typed).expanduser()
        if path.is_file() if kind == "file" else path.is_dir():
            return str(path.absolute())
        tell(say["gone"])


def where(say: dict, ask) -> str | None:
    """Where a scan looks: a few folders, one the person writes, or the whole drive (last, with its warning).
    None goes back. Nothing here is a default: a scan with no answer does not start (heat emergency, 2026-12-11)."""
    home = Path.home()
    named = {"1": home / "Downloads", "2": home / "Documents", "3": home / "Pictures"}
    while True:
        typed = ask(fit(say["where"]) + "\n> ").strip().strip("\"'").strip()
        if not typed:
            return None
        if typed in named:
            if named[typed].is_dir():
                return str(named[typed])
            tell(say["gone"])
        elif typed == "4":
            return detail("folder", say, ask)
        elif typed == "5":
            return home.anchor or "/"
        else:
            tell(say["gone"])


def show(said: str, say: dict) -> None:
    lines = said.strip().splitlines()
    tell("\n".join([*([say["english"], ""] if say["english"] and lines else []), *lines[:LINES]]))
    if len(lines) > LINES:
        tell(f"... +{len(lines) - LINES}")


def fan_rpm() -> int | None:
    """How fast the fan turns, or None where this computer does not say (ThinkPad: TPFanControl's file; Linux: hwmon)."""
    from fieldkit.thermal import sensors
    return sensors.fan_speed()


def heat(say: dict) -> int:
    from fieldkit import admission
    degrees = admission.temperature()
    if degrees is None:
        tell(say["failed"])
        return 1
    rpm = fan_rpm()
    fan = say["fan"].replace("{found}", f"{rpm:,}") if rpm else say["nofan"]       # both halves of the promise (finding 18)
    tell(say["heat"].replace("{found}", str(round(degrees))), fan, say["hot" if degrees >= HOT else "cool"])
    return 0


def busy(say: dict) -> int:
    """The five programs that use the most, each once, with all its processes."""
    import time

    import psutil

    def each():
        for p in psutil.process_iter(["name", "cpu_times", "memory_info"]):
            if p.pid and p.info["name"] and p.info["cpu_times"] and p.info["memory_info"]:
                yield p.pid, p.info["name"], sum(p.info["cpu_times"][:2]), p.info["memory_info"].rss
    before, began = {pid: spent for pid, _, spent, _ in each()}, time.monotonic()
    time.sleep(1)
    took = (time.monotonic() - began) * (psutil.cpu_count() or 1)
    use: dict[str, list[float]] = {}
    for pid, name, spent, memory in each():
        row = use.setdefault(name.removesuffix(".exe"), [0.0, 0.0])
        row[0] += max(0.0, spent - before.get(pid, spent)) / took
        row[1] += memory
    total = psutil.virtual_memory().total
    tell(say["busy"])
    for name, (cpu, memory) in sorted(use.items(), key=lambda r: -(r[1][0] + r[1][1] / total))[:5]:
        tell(f"  {name:<32} {cpu:>4.0%}  {memory / 2**30:>5.1f} GB")
    return 0


def system() -> str:
    return {"win32": "windows", "darwin": "darwin"}.get(sys.platform, "linux")


def wifi(say: dict, radios=None, links=None) -> int:
    """The Wi-Fi check in plain words, where the Linux one does not run. It only reads: the cards, what they are
    connected to, and whether a well known address server answers (fieldkit/network/triage.py, PROBES)."""
    if radios is None:
        from fieldkit.network import radios as cards, triage
        radios, links = cards.list_radios(), triage.gather_interfaces(test_links=True)
    on = [r for r in radios if r.status.lower() not in ("disabled", "software off", "hard blocked", "not present")]
    if not on:
        tell(say["woff" if radios else "wnone"])
    else:
        # Windows may refuse to name the network (its location setting): an address on the card is still a connection.
        names = {i.alias for i in links or () if i.status == "Up" and i.ipv4}
        joined = next((r for r in on if r.connected_ssid), None) or next((r for r in on if r.name in names), None)
        if joined is None:
            tell(say["wnot"])
        else:
            tell(say["wconn"].replace("{found}", joined.connected_ssid or joined.name))
            signal = re.search(r"signal (\d+)%", str(joined.link or ""))
            if signal:
                tell(say["wgood" if int(signal[1]) >= WEAK else "wweak"].replace("{found}", signal[1]))
    tell(say["wnet" if any(i.internet for i in links or ()) else "wnonet"])
    tell(say["wsafe"])
    return 0


def start(record_id: str, code: str = "", ask=asking.read, at_keyboard=person) -> int:
    from fieldkit import agent
    warnings.simplefilter("ignore")                         # about our code, not for the person
    name = record_id.removeprefix("tool:")
    how = starts().get(name)
    if how is None:
        card = agent._find_card(name) if name and record_id.startswith("tool:") else None
        if card and card.get("safety") == "read-only" and not any(i.get("required") for i in card.get("inputs") or [])                 and set(card.get("effects") or []) <= {"reads-files"}:
            how = {"limit": AUTO_S}                           # it only reads and asks for nothing: show it, for a while
        else:
            tell("That cannot be started from here.")
            return 3
    say = {**SAY, **((findlist.languages().get(code) or {}).get("say") or {})}
    try:
        if how.get(system()) == "wifi":
            tell(say["wait"], flush=True)
            return wifi(say)
        if how.get("ask"):                                    # never a question for a tool that cannot run here
            card = agent._find_card(name)
            refusal = agent.platform_refusal(card["id"], card.get("platforms"), card.get("platforms_why"))
            if refusal:
                raise agent.Refused(refusal)
        inputs = dict(how.get("inputs") or {})
        if inputs.get("paths") == "home":
            inputs["paths"] = [str(Path.home())]
        for key, kind in (how.get("ask") or {}).items():
            answer = detail(kind, say, ask)
            if answer is None:
                return 0
            inputs[key] = f"*{answer}*" if key == "name" else answer
        tell(say["wait"], flush=True)
        if how.get("answer"):                                 # a plain sentence instead of the tool's own text
            return {"heat": heat, "busy": busy}[how["answer"]](say)
        card = dict(agent._find_card(name))
        card["entry"] = [part for part in card["entry"] if part != "--json"]        # for a person, not for a program
        if how.get("entry"):                                 # one of the tool's commands, with its text for a person
            card["entry"] = [card["entry"][0], *how["entry"]]
        if how.get("looks"):                                 # with these inputs it only reads (goals.yaml says why)
            card["safety"] = "read-only"
        if card.get("safety") != "read-only" and (card.get("modes") or {}).get("preview"):
            seen = []
            if how.get("would"):                              # one plain sentence says all of it
                tell(say[how["would"]] + "".join(f"\n  {v}" for v in inputs.values()))
            else:
                plan = agent.run(name, inputs, mode="preview", cards=[card])
                seen = asking.printed(show, plan["output"], say)
                if not plan["ok"]:
                    tell(say["failed"])
                    return 1
            above = ["", say["would"]]
            if __import__("fieldkit.method.undo", fromlist=["x"]).cannot_undo(card["id"]):                  # the warning comes BEFORE the yes
                above.append(say["final"])
            above += seen
            # A pipe or an AI agent can type too: its yes is not a person's.
            if not at_keyboard():
                tell("\n".join(above))
                sure = False
            else:
                sure = asking.pick(fit(say["sure"].replace("{typed}", say["yesword"])) + "\n> ", above, ask=ask,
                                   say=tell).lower() == say["yesword"]
            if not sure:
                tell(say["kept"])
                return 0
            done = agent.run(name, inputs, approve=True, cards=[card])
            if not (done["ok"] and how.get("would")):        # its own sentence said it already
                show(done["output"], say)
            tell(say["done"] if done["ok"] else say["failed"])
            if done["ok"] and done.get("undoable"):
                tell(say["undohint"])
            return 0 if done["ok"] else 1
        said = agent.run(name, inputs, cards=[card], timeout=how.get("limit", 600))
        show(said["output"], say)                            # what it found is in its text, whatever the exit code
        if not said["output"].strip():
            tell(say["done"] if said["ok"] else say["failed"])
        return 0
    except agent.Refused as why:
        tell(say["failed"], str(why).split(" NEXT:")[0])
        return 1
    except (EOFError, KeyboardInterrupt):
        tell("\n" + say["kept"])
        return 0
