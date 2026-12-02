"""Entry point for fieldkit tidy. Full reports retain data and command evidence for each item."""
import argparse
import json
import re
import sys
import time
from pathlib import Path

from fieldkit.lifecycle import board
from fieldkit.method import shiptags
from fieldkit.peers import link
from . import actions, inventory, ports


def headline(issues):
    return f"TIDY {len(issues)} open" if issues else "TIDY OK"


def peers(repo, slug, end):
    reports = {}
    household = link.household() or {}
    for device in household.get("devices", []):
        name = device["name"]
        if name == household.get("me"):
            continue
        left = end - time.monotonic()
        if not slug or left <= 0:
            reports[name] = "NOT VERIFIED: time budget or repository identity unavailable"
            continue
        try:
            raw = inventory.call(repo, [sys.executable,"-m","fieldkit","peers","link","probe","tidy-status",
                                       slug,"--device",name,"--json"], timeout=left)
            result = json.loads(raw)
            reports[name] = result["data"]["headline"] if result.get("ok") else "NOT VERIFIED"
        except (inventory.Unverified, KeyError, ValueError):
            reports[name] = "NOT VERIFIED: peer unavailable"
    return reports


def feature_hints(repo, proof):
    for row in proof["rows"]:
        if row["class"] != "NOT-IN-RELEASE":
            continue
        diff = inventory.call(repo, ["git","diff","--unified=0",f"{proof['release']}...{row['tip']}","--",
                                    "*.go","*.rs","*.py"])
        names = set(re.findall(r"^\+\s*(?:pub\s+)?(?:async\s+)?(?:fn|def|func)\s+(?:\([^)]*\)\s+)?([A-Za-z_]\w*)",
                               diff, re.MULTILINE))
        row["feature_hints"] = {n: bool(inventory.call(repo, ["git","grep","-l","-F","-w","-e",n,
                                                               proof["release"],"--"], allowed=(0,1)))
                                for n in sorted(names)}


def inspect(repo, a):
    started = time.monotonic()
    if a.command == "status":
        data = inventory.snapshot(repo)
    else:
        data = inventory.full(repo, a.ref, a.claims)
        if a.port_run is not None:
            ports.record(repo, a.port_run, data["proof"].get("release"), a.build_job, a.release_test_job)
            data["proof"] = inventory.proof(repo, a.ref, a.claims)
        if a.verify_features:
            feature_hints(repo, data["proof"])
        planned, issues = actions.plan(data)
        data["actions"] = planned
        data["open"] = issues + [f"{s['op']} {s['item']}" for s in planned]
        for c in data["proof"].get("claims", []):
            if c["verdict"] != "CONFIRMED":
                data["open"].append(f"{c['verdict']} {c['claim']}: {c['evidence']}")
    data["peers"] = peers(repo, data.get("slug"), started + (9.8 if a.command == "status" else 45))
    data["open"].extend(f"{k}: {v}" for k,v in data["peers"].items() if v != "TIDY OK")
    return data


def record(repo, data):
    path = board.plan_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a",encoding="utf-8") as stream:
        stream.write(f"| Tidy {board._cell(repo.name)} | {headline(data['open'])} | Verified local inventory | "
                     "fieldkit tidy verify | " + board._cell("; ".join(data["open"]), 400) + " | tidy run |\n")


def one(repo, a):
    data = inspect(repo, a)
    if a.command != "run" or a.dry_run:
        return data
    planned = data["actions"] if a.apply else [s for s in data["actions"] if s["op"] == "brief"]
    log = []
    if planned:
        log = actions.apply(repo, data, planned)
    after = inspect(repo, a)
    after["before"] = headline(data["open"])
    after["results"] = log
    record(repo, after)
    return after


def configure(ap):
    ap.add_argument("command", choices=("status","prove","plan","run","verify"))
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ref")
    ap.add_argument("--claims")
    ap.add_argument("--port-run", type=int, help="import a completed trial merge CI run as parking evidence")
    ap.add_argument("--build-job", help="exact CI job name for the trial build")
    ap.add_argument("--release-test-job", help="exact CI job name running the published release tests")
    ap.add_argument("--verify-features", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--json", action="store_true")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="perform eligible planned actions")
    mode.add_argument("--dry-run", action="store_true", help="print planned actions without changing checkouts")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit tidy")
    configure(ap)
    a = ap.parse_args(argv)
    if a.port_run is not None and (a.command != "prove" or a.all):
        ap.error("--port-run requires prove on one repository")
    if a.apply and a.command != "run":
        ap.error("--apply requires run")
    if a.apply and a.ref:
        ap.error("mutations require the latest published release")
    reports = []
    try:
        repos = [(str(Path(a.repo).resolve()), Path(a.repo).resolve())] if not a.all else [
            (r["slug"], shiptags.find_local(r["slug"])) for r in shiptags.owner_repos()]
        for name, path in repos:
            try:
                if path is None:
                    raise inventory.Unverified("no local checkout")
                data = one(path, a)
            except (inventory.Unverified, RuntimeError, OSError, KeyError, ValueError) as e:
                data = {"open":[f"NOT VERIFIED: {e}"]}
            reports.append(dict(data, repo=name, verdict=headline(data["open"])))
    except (RuntimeError, OSError, ValueError) as error:
        reports.append({"repo":"owner inventory","open":[str(error)],"verdict":"TIDY 1 open"})
    issues = [s for d in reports for s in d["open"]]
    nxt = "fieldkit tidy verify" if not issues else (
        "fieldkit tidy run --apply" if a.command in ("plan","run") else "fieldkit tidy plan")
    if a.all:
        nxt += " --all"
    elif a.repo != ".":
        nxt += " --repo " + json.dumps(str(Path(a.repo).resolve()).replace("\\","/"),ensure_ascii=False)
    if a.json:
        print(json.dumps({"verdict":headline(issues),"reports":reports,"next":nxt},ensure_ascii=False))
    else:
        print(headline(issues))
        if not a.quiet:
            for data in reports:
                print(f"{data['repo']}  {data.get('before', '')}  {data['verdict']}")
                for r in data.get("proof", {}).get("rows", []):
                    print(f"{r['item']}\t{r['class']}\t{r['proof']}\t{r['state']}")
                    if r["class"] == "REAL-WORK":
                        print("NEXT: fieldkit ship commit --message-file MESSAGE.txt")
                for c in data.get("proof", {}).get("claims", []):
                    print(f"{c['verdict']} {c['claim']}: {c['evidence']}")
                for msg in data.get("results", []):
                    print(msg)
                for s in data["open"]:
                    print(f"{s} NEXT: {nxt}")
        print(f"NEXT: {nxt}")
    return 3 if issues else 0
