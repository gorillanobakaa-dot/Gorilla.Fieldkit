"""MCP server: the agent interface for any MCP client (LM Studio, Gorilla OpenCode, Claude).

    fieldkit mcp          # speaks MCP over stdio (JSON-RPC 2.0, one message per line)

Tools offered: discover, describe, run, undo, next, readiness.

Rule: a model can never approve an irreversible change through this server. `run`
has no approve argument here; irreversible and unknown-safety tools answer with
a refusal telling the model to show the owner a preview. The owner approves on
the command line: `fieldkit agent run TOOL --input k=v --approve`.
Approval must come from a person, not from text a model produced.
The same holds for decisions: build_harness_briefs lists the open decision briefs read-only;
there is no tool that records an answer (`fieldkit build-harness decide`, real terminal only).

Every answer is labelled, so a client that trusts this server as local (Gorilla OpenCode:
"trust": "local") asks and taints only when it has to:
    _meta.untrusted   true when the answer carries text someone else wrote (a downloaded document,
                      study materials, Firefox source, a web page): the card's `output` field, and
                      true for any card that does not say "own". Missing = untrusted.
    _meta.egress      true when the call went off the machine.
A tool whose card has the `network` effect runs only when the call says network=true, so a client
knows before the call whether it leaves the machine (and can ask the person first).
"""
import json
import os
from pathlib import Path
import sys
import time

from . import __version__, agent
from .core import next as nxt
from .core.pipeline import Pipeline
from .desk import readiness

PROTOCOL = "2024-11-05"

AUDIT_TOOL = {"name": "clean_slate_audit", "description": "Read-only audit of configured scratch folders.",
              "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
              "annotations": {"title": "Audit the scratch folders", "readOnlyHint": True, "destructiveHint": False,
                              "openWorldHint": False}}

TOOLS = [
    # 2026-10-19, Gemma 4 E2B through Gorilla OpenCode: asked about the TV, an Office file and the cooling profile,
    # it read these ten names, decided Fieldkit "is focused on build harnesses" and answered "no such tool" three
    # times without searching. The catalogue is behind discover; the description must say so, first.
    # 2026-10-24, Gemma 4 12B: asked "how many tools", it repeated "hundreds" from this text (a typed figure, never
    # measured) and dismissed readiness as "for verified tools". The count is readiness's job; this text says so.
    {"name": "discover", "description": "START HERE. Fieldkit has many tools on this computer that are NOT "
                                        "listed as separate tools (to COUNT them, call readiness): the TV and HDMI, "
                                        "fans and cooling profiles, Word, "
                                        "Excel and PDF files, privacy checks, disk sizes, Wi-Fi and the network, "
                                        "backups, icons, builds and more. Search them here with the person's own "
                                        "words BEFORE you ever say Fieldkit cannot do something. Returns up to 8 "
                                        "tools, most trusted first, with their exact names and inputs (a trailing ? "
                                        "means optional), and RECIPES: how something was done on this computer "
                                        "before, to read with describe and follow, never to run.",
     "inputSchema": {"type": "object", "properties": {"goal": {"type": "string"}}, "required": ["goal"]}},
    {"name": "describe", "description": "Show a tool's card (use the exact name discover gave): inputs with types, "
                                        "safety, how it is verified. For a recipe: the problem, the steps, the key "
                                        "facts and what happened when it was done.",
     "inputSchema": {"type": "object", "properties": {"tool": {"type": "string"}}, "required": ["tool"]}},
    {"name": "run", "description": "Run a tool found with discover, by its exact name, with named inputs. Tools that "
                                   "change things: use mode=preview "
                                   "first (nothing changes), then mode=apply. Irreversible tools need the owner. "
                                   "Tools that go online need network=true.",
     "inputSchema": {"type": "object", "properties": {
         "tool": {"type": "string"}, "inputs": {"type": "object"},
         "mode": {"type": "string", "enum": ["preview", "apply"]},
         "network": {"type": "boolean"}}, "required": ["tool"]}},
    {"name": "undo", "description": "Put back the files a previous run changed (by run_id).",
     "inputSchema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]}},
    {"name": "next", "description": "For a pipeline (e.g. debian-kernel): the one next thing to do.",
     "inputSchema": {"type": "object", "properties": {"pipeline": {"type": "string"}}, "required": ["pipeline"]}},
    {"name": "readiness", "description": "COUNTS Fieldkit's tools, measured now: the total on this computer and how "
                                         "many are verified / tested / carded / only gathered. Use it to answer "
                                         "'how many tools do I have'.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "build_harness_status", "description": "Where the current build job stands: steps done, the "
     "current step, checkpoints. Call this first in a new chat.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "build_harness_next", "description": "Your ONE next job in the build: what to do, the only files "
     "you may change, the text you need, and how it will be checked. Do only this job.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "build_harness_submit", "description": "Say the job is done. The harness checks your change; if it "
     "fails, your change is put back and you get the reasons. Never claim it works yourself.",
     "inputSchema": {"type": "object", "properties": {"note": {"type": "string"}}}},
    {"name": "build_harness_briefs", "description": "Read-only. The decisions waiting for the person, each as a full "
     "brief (what is affected, verbatim; every option and its cost; the recommendation). Show the brief instead of "
     "asking a question. Optional id: one brief in full. You cannot record an answer: only the person can, at a terminal.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}}},
    {"name": "antigravity_start_session",
     "description": "Start a visible Economy-mode (cap=0) Antigravity IDE or agy CLI session: either atomic rotation "
                    "handover (preserving the original plan SHA-256) or a fresh --side job with /goal, model, and effort "
                    "without marking any other session as replaced.",
     "inputSchema": {"type": "object", "properties": {
         "title": {"type": "string"},
         "side": {"type": "boolean"},
         "prompt": {"type": "string"},
         "done": {"type": "string"},
         "next": {"type": "string"},
         "not_verified": {"type": "string"},
         "learned": {"type": "string", "description": "what the files read taught, one line each: file, lines, "
                     "finding; the successor has none of your context"},
         "brief_path": {"type": "string"},
         "job_id": {"type": "string"},
         "plan_file": {"type": "string"},
         "model": {"type": "string"},
         "effort": {"type": "string", "enum": ["low", "medium", "high", "xhigh", "max"]},
         "session_id": {"type": "string"},
         "transcript_path": {"type": "string"},
         "session_mode": {"type": "string"},
         "surface": {"type": "string", "enum": ["auto", "ide", "cli"]},
         "project_id": {"type": "string"},
         "cwd": {"type": "string"},
         "pin": {"type": "boolean"},
     }, "required": ["title"]}},
]


# Tools that only read Fieldkit's own registry and state: marked with the MCP standard's readOnlyHint, so a client
# that trusts this server can answer them without asking the person each time (2026-10-19: the owner was asked to
# approve every discover and describe while looking for one HDMI tool). run, undo, next and the build_harness jobs
# that hand out or check work are NOT marked; fail closed: a tool missing here is treated as one that changes things.
READ_ONLY = {"discover", "describe", "readiness", "build_harness_status", "build_harness_briefs"}
for _t in TOOLS:
    _t["annotations"] = {"title": _t["name"].replace("_", " ").capitalize(),
                         "readOnlyHint": _t["name"] in READ_ONLY, "destructiveHint": _t["name"] not in READ_ONLY,
                         "openWorldHint": _t["name"] == "run"}

RECORDER = None       # set by serve(): state/recorder/mcp-<date>.jsonl


def record(tool, args, text, err, seconds):
    """Flight recorder: every call the model makes, as one JSON line. Never raises."""
    if RECORDER is None:
        return
    try:
        RECORDER.parent.mkdir(parents=True, exist_ok=True)
        with open(RECORDER, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "pid": os.getpid(), "tool": tool,
                                "args": {k: (v if len(str(v)) < 2000 else str(v)[:2000] + "...")
                                         for k, v in args.items()},
                                "error": err, "seconds": round(seconds, 2), "answer": text[:4000],
                                "answer_chars": len(text)}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _text(lines):
    return "\n".join(lines) if isinstance(lines, list) else str(lines)


def offered():
    """FIELDKIT_MCP_TOOLS=a,b limits what this server offers (the harness worker gets only what a job needs)."""
    if os.getenv("FIELDKIT_AUDIT_ONLY") == "1":
        return [AUDIT_TOOL]
    allow = {x.strip() for x in os.environ.get("FIELDKIT_MCP_TOOLS", "").split(",") if x.strip()}
    return [t for t in TOOLS if not allow or t["name"] in allow]


# Answers made only of Fieldkit's own registry, pipelines and verdicts. Everything else is untrusted.
OWN_ANSWERS = {"discover", "describe", "undo", "next", "readiness", "build_harness_status", "build_harness_submit", "antigravity_start_session"}


def labels(name, args, cards=None):
    """-> {"untrusted": bool, "egress": bool} for this call, decided before it runs (fails closed)."""
    if name == "run":
        try:
            card = agent._find_card(args.get("tool", ""), cards)
        except agent.Refused:
            return {"untrusted": False, "egress": False}          # the refusal is Fieldkit's own text
        return {"untrusted": card.get("output", "third-party") != "own",
                "egress": "network" in (card.get("effects") or [])}
    return {"untrusted": name not in OWN_ANSWERS, "egress": False}


def call_tool(name, args):
    """-> (text, is_error). Every refusal is a normal answer with a NEXT line, not a crash."""
    if name not in {t["name"] for t in offered()}:
        return f"no tool {name!r} on this server", True
    if name == AUDIT_TOOL["name"]:
        from .capture import audit

        if args:
            return "clean_slate_audit accepts no input", True
        report = audit.local()
        return json.dumps(report), audit.partial(report)
    if name == "run" and labels(name, args)["egress"] and args.get("network") is not True:
        return (f"REFUSED: '{args.get('tool')}' goes online. NEXT: call run again with network=true, so the "
                "person can be asked first."), False
    try:
        if name == "discover":
            hits = agent.discover(args.get("goal", ""), limit=8)
            if not hits:
                return "No reviewed tool fits that goal.\nNEXT: rephrase in plain words, or ask the owner.", False
            rows = []
            for h in hits:
                if h.get("kind") == "recipe":
                    rows.append(f"- {h['tool']} [RECIPE: read it, never run it] {h['title']}")
                else:
                    rows.append(f"- {h['tool']} [{h['trust']}, {h['safety']}] {h['title']}  inputs: "
                                f"{', '.join(h['inputs']) or 'none'}")
            return _text(rows + ["NEXT: describe the best one, then run it (a recipe: describe it and follow "
                                 "its steps)."]), False
        if name == "describe":
            c = agent.describe(args.get("tool", ""))
            if c.get("trust") == "recipe":
                return c["text"] + "\nNEXT: follow these steps yourself; a recipe is never run.", False
            ins = [f"  {i['name']} ({i.get('type', 'str')}{', required' if i.get('required') else ''})"
                   f"{' one of ' + str(i['choices']) if i.get('choices') else ''}: {i.get('help', '')}"
                   for i in c.get("inputs") or []]
            modes = c.get("modes") or {}
            return _text([f"{c['id']}: {c.get('title', '')}", f"trust: {c['trust']}; safety: {c.get('safety')}",
                          "inputs:"] + (ins or ["  none"]) +
                         [f"preview: {'yes' if modes.get('preview') else 'no'}; verify checks: "
                          f"{len(modes.get('verify') or [])}",
                          "NEXT: run it" + (" with mode=preview first." if c.get("safety") != "read-only" else ".")]), \
                False
        if name == "run":
            rec = agent.run(args.get("tool", ""), args.get("inputs") or {}, mode=args.get("mode") or "apply",
                            approve=False)                      # never from a model
            # an error if the tool failed OR its verify checks failed (read-only tools included)
            return _text(rec["answer"]), not rec.get("ok", True) or rec.get("verified") is False
        if name == "undo":
            res = agent.undo(args.get("run_id", ""))           # no approve here: edited files stay refused
            return _text(res["answer"]), not res.get("ok", True)
        if name == "next":
            from .cli import _pipeline_path
            d = nxt.decide(Pipeline.load(_pipeline_path(args.get("pipeline", "")), strict=False))
            return _text(nxt.lines(d)), False
        if name == "readiness":
            return _text(readiness.lines(readiness.report())), False
        if name == "antigravity_start_session":
            from .antigravity import session_start
            use_side = bool(args.get("side") or (args.get("prompt") and not args.get("done") and not args.get("next") and not args.get("brief_path")))
            if use_side:
                side_prompt = args.get("prompt") or ""
                if not side_prompt and args.get("brief_path"):
                    side_prompt = Path(args["brief_path"]).read_text(encoding="utf-8")
                res = session_start.open_side_sessions(
                    [args.get("title", "")],
                    prompt=side_prompt,
                    model=args.get("model"),
                    effort=args.get("effort"),
                    session_mode=args.get("session_mode") or "1",
                    surface=args.get("surface") or "auto",
                    project_id=args.get("project_id"),
                    cwd=args.get("cwd"),
                    pin=True if args.get("pin") is None else bool(args.get("pin")),
                )
            else:
                res = session_start.start_session(
                    args.get("title", ""),
                    brief_path=args.get("brief_path"),
                    session_id=args.get("session_id"),
                    transcript_path=args.get("transcript_path"),
                    done=args.get("done", ""),
                    next_=args.get("next", ""),
                    not_verified=args.get("not_verified", "-"),
                    learned=args.get("learned") or "",
                    job_id=args.get("job_id"),
                    plan_file=args.get("plan_file"),
                    model=args.get("model"),
                    effort=args.get("effort"),
                    session_mode=args.get("session_mode") or "1",
                    surface=args.get("surface") or "auto",
                    project_id=args.get("project_id"),
                    cwd=args.get("cwd"),
                    pin=True if args.get("pin") is None else bool(args.get("pin")),
                )
            return json.dumps(res, ensure_ascii=False), not res.get("ok", True)
        if name.startswith("build_harness_"):
            from .buildh import cli as bh
            return bh.mcp_call(name, args)
    except agent.Refused as e:
        return f"REFUSED: {e}", False
    except SystemExit as e:
        return f"REFUSED: {e}", False


def handle(msg):
    """One JSON-RPC message -> a response dict, or None for notifications."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        result = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                  "serverInfo": {"name": "fieldkit", "version": __version__}}
    elif method == "tools/list":
        result = {"tools": offered()}
    elif method == "tools/call":
        t0 = time.time()
        name, args = params.get("name"), params.get("arguments") or {}
        text, err = call_tool(name, args)
        if os.getenv("FIELDKIT_AUDIT_ONLY") != "1":
            record(name, args, text, err, time.time() - t0)
        meta = labels(name, args)
        if text.startswith("REFUSED:") and name == "run":
            meta = {"untrusted": False, "egress": False}        # refused before anything ran: Fieldkit's own words
        result = {"content": [{"type": "text", "text": text}], "isError": err, "_meta": meta}
    elif method == "ping":
        result = {}
    elif mid is None:
        return None                                              # a notification: no reply
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return None if mid is None else {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=None, stdout=None, recorder=None):
    global RECORDER
    from .core import settings
    # FIELDKIT_RECORDER points the log elsewhere; the test suite sets it so tests never
    # write into the real evidence (2026-09-30: test calls appeared in a live run's log).
    RECORDER = recorder or (Path(os.environ["FIELDKIT_RECORDER"]) if os.environ.get("FIELDKIT_RECORDER") else
                            settings.state_root() / "state" / "recorder" / f"mcp-{time.strftime('%Y%m%d')}.jsonl")
    if os.environ.get("FIELDKIT_MCP_LOG") == "off":        # the store plugin sets it: no copy of a talk is kept
        RECORDER = None
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = handle(msg)
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
