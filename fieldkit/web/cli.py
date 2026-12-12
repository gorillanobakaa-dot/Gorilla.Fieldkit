"""fieldkit web: browsers | fetch URL | more CURSOR | download URL --output FILE | search QUERY | doctor.

Exit 0 fine, 1 error (no browser can be driven, all failed), 3 findings (a page still blocked after the browser, a
doctor with something that cannot be driven, a search with no results).
"""
import argparse

from ..method import emit
from . import browser, doctor, gorilla, rule
from . import search as searchmod


def _http(url, timeout):
    """The evidence fetcher, the HTTP reader. -> (snapshot record, text). Raises evidence.fetch.Refused."""
    from ..evidence.fetch import Fetcher
    from ..evidence.store import Store
    store = Store()
    rec = Fetcher(store, timeout=timeout).fetch(url)
    return rec, (store.text(rec) or "")


def fetch(url, mode="auto", engine=None, timeout=30, http=_http, browse=browser.fetch,
          program=None, max_tokens=2000, js="auto", links=False, third_party=False, allow_private=False):
    """-> result dict: via ('http'|'gorilla-web'|'browser'), reason, title, final_url, text."""
    out = {"url": url, "via": "", "reason": ""}
    if mode == "gorilla-web":
        return out | gorilla.fetch(
            url, max_tokens=max_tokens, js=js, third_party=third_party,
            links=links, allow_private=allow_private, timeout=timeout, program=program,
        )
    if mode == "auto":
        gw_wanted = js != "auto" or links or third_party or allow_private or max_tokens != 2000
        exe = program if program is not None else (gorilla.installed() if http is _http and browse is browser.fetch else None)
        if gw_wanted and exe:
            return out | gorilla.fetch(
                url, max_tokens=max_tokens, js=js, third_party=third_party,
                links=links, allow_private=allow_private, timeout=timeout, program=exe,
            )
        try:
            rec, text = http(url, timeout)
        except OSError as e:                              # a network failure: Gorilla.Web or browser may do better
            out["reason"] = f"HTTP reader failed: {e}"
        else:                                             # Refused (robots.txt, private address) is not caught: obeyed
            why = rule.blocked_or_empty(rec)
            if not why:
                return out | {"via": "http", "ok": True, "title": rec.get("title", ""), "final_url": rec["final_url"],
                              "status": rec["status"], "text": text}
            out["reason"] = why
        if exe:
            try:
                got = gorilla.fetch(
                    url, max_tokens=max_tokens, js=js, third_party=third_party,
                    links=links, allow_private=allow_private, timeout=timeout, program=exe,
                )
            except gorilla.GorillaWebError as e:
                if e.status in ("CAPTCHA_REQUIRED", "BLOCKED_BY_POLICY"):
                    return out | {"via": "gorilla-web", "ok": False, "status": e.status, "title": "",
                                  "final_url": url, "text": "", "error": e.detail, "retryable": e.retryable}
                out["reason"] = f"{out['reason']}; gorilla-web: {e.status}"
            else:
                if not rule.text_unusable(got["text"]):
                    return out | got
                out["reason"] = f"{out['reason']}; gorilla-web: unusable text"
    got = browse(url, browser=mode, engine=engine, timeout=timeout)
    return out | {"via": "browser", "ok": True, "browser": got["browser"], "engine": got["engine"],
                  "method": got["method"], "tried": got["tried"], "title": got["title"],
                  "final_url": got["final_url"], "text": got["text"]}


def _doc_lines(d):
    if d["via"] == "browser":
        who = f"browser {d['browser']} ({d['method']})"
    elif d["via"] == "gorilla-web":
        who = f"gorilla-web ({d.get('status', 'OK')})"
    else:
        who = "http"
    yield f"via {who}" + (f" ({d['reason']})" if d.get("reason") else "") + f"  {d['final_url']}"
    for t in d.get("tried") or ():
        yield f"  first failed: {t['browser']}: {t['error']}"
    if d.get("title"):
        yield f"title: {d['title']}"
    for note in d.get("notes") or ():
        yield f"note: {note}"
    if d.get("error"):
        yield f"error: {d['error']}"
    yield ""
    yield d.get("text", "")
    if d.get("next"):
        yield ""
        yield f"next: {d['next']}"


def _fetch(a):
    from ..evidence.fetch import Refused
    try:
        r = fetch(
            a.url, a.browser, a.engine, a.timeout,
            max_tokens=a.max_tokens, js=a.js, links=a.links,
            third_party=a.third_party, allow_private=a.allow_private,
        )
    except (Refused, browser.BrowserError, gorilla.GorillaWebError) as e:
        emit({"ok": False, "url": a.url, "error": str(e), "next": "fieldkit web doctor"}, a.json,
             lambda d: [f"REFUSED/FAILED: {d['error']}"])
        return 1
    if r["via"] == "browser":
        r["ok"] = not rule.text_unusable(r["text"])
    if not r["ok"]:
        r.setdefault("next", "the page is still blocked or empty: cite another source")
    elif not r.get("next"):
        r["next"] = ""
    emit(r, a.json, _doc_lines)
    return 0 if r["ok"] else 3


def _more(a):
    try:
        r = gorilla.more(a.cursor, max_tokens=a.max_tokens)
    except gorilla.GorillaWebError as e:
        emit({"ok": False, "cursor": a.cursor, "status": e.status, "error": e.detail, "retryable": e.retryable},
             a.json, lambda d: [f"{d['status']}: {d['error']}"])
        return 1
    emit(r, a.json, _doc_lines)
    return 0


def _download(a):
    try:
        r = gorilla.download(
            a.url, a.output, max_bytes=a.max_bytes, timeout=a.timeout, allow_private=a.allow_private,
        )
    except gorilla.GorillaWebError as e:
        emit({"ok": False, "url": a.url, "status": e.status, "error": e.detail, "retryable": e.retryable},
             a.json, lambda d: [f"{d['status']}: {d['error']}"])
        return 1

    def lines(d):
        yield f"OK {d['url']}"
        yield f"file: {d['file']}"
        yield f"bytes: {d['bytes']}"
        if d["content_type"]:
            yield f"type: {d['content_type']}"
        yield f"sha256: {d['sha256']}"

    emit(r, a.json, lines)
    return 0


def _browsers(a):
    rows = browser.installed()
    emit({"ok": True, "browsers": rows, "next": "fieldkit web doctor (the ones that cannot be driven)"}, a.json,
         lambda d: [f"{r['name']:<22} {r['version']:<18} {r['engine']:<9} {r['method'] or 'NOT DRIVABLE':<18} {r['path']}"
                    for r in d["browsers"]] or ["no browser found"])
    return 0 if rows else 3


def searched_with(d):
    """One plain line: what ran, never a browser it did not open (E10 test 2, findings 24 and 25)."""
    if d.get("via") == "gorilla-web":
        return f"Searched the internet with Gorilla Web ({d.get('engine') or 'its engines'}), direct, no browser opened."
    return f"Searched with {d.get('engine') or '-'} via {d.get('via') or '-'}."


def _search(a):
    try:
        r = searchmod.search(a.query, a.engine, a.n, a.timeout)
    except browser.BrowserError as e:
        emit({"ok": False, "error": str(e)}, a.json, lambda d: [d["error"]])
        return 2
    r["ok"] = bool(r["results"])
    r["next"] = "" if r["ok"] else "no engine answered: " + "; ".join(r["tried"])

    def lines(d):
        yield searched_with(d)
        shown = len(d["results"])
        if d["ok"] and shown < a.n:           # said once: why fewer than asked (E10 test 2, finding 25)
            yield f"Showing {shown} (the most this search gives at once; you asked for {a.n})."
        for i, x in enumerate(d["results"], 1):
            yield f"{i}. {x['title']}\n   {x['url']}\n   {x['snippet']}"
        if not d["results"]:
            yield d["next"]
    emit(r, a.json, lines)
    return 0 if r["ok"] else 3


def _doctor(a):
    rows = doctor.check()
    bad = [r for r in rows if not r["ok"]]
    out = {"ok": not bad, "checks": rows, "next": "" if not bad else "do the fix lines yourself; nothing was changed"}

    def lines(d):
        for r in d["checks"]:
            yield f"[{'ok' if r['ok'] else 'CANNOT'}] {r['item']}: {r['detail']}"
            if r["fix"]:
                yield f"    fix: {r['fix']}"
    emit(out, a.json, lines)
    return 0 if not bad else 3


def main(argv):
    p = argparse.ArgumentParser(prog="fieldkit web", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("browsers", help="every browser installed, its engine and the method that drives it")
    b.add_argument("--json", action="store_true")
    b.set_defaults(fn=_browsers)
    f = sub.add_parser("fetch", help="a page as text: HTTP first, Gorilla.Web or an installed headless browser when blocked or empty")
    f.add_argument("url")
    f.add_argument("--browser", default="auto", help="auto, gorilla-web, or part of a browser's name (edge, chrome, firefox, safari)")
    f.add_argument("--engine", choices=("chromium", "gecko", "webkit"))
    f.add_argument("--timeout", type=float, default=30)
    f.add_argument("--max-tokens", type=int, default=2000)
    f.add_argument("--js", choices=("auto", "on", "off"), default="auto")
    f.add_argument("--links", action="store_true")
    f.add_argument("--third-party", action="store_true")
    f.add_argument("--allow-private", action="store_true")
    f.add_argument("--json", action="store_true")
    f.set_defaults(fn=_fetch)
    m = sub.add_parser("more", help="read the next slice of a saved Gorilla.Web page or search using its cursor")
    m.add_argument("cursor")
    m.add_argument("--max-tokens", type=int, default=2000)
    m.add_argument("--json", action="store_true")
    m.set_defaults(fn=_more)
    dl = sub.add_parser("download", help="save a URL to a new local file through Gorilla.Web and print its SHA-256")
    dl.add_argument("url")
    dl.add_argument("--output", required=True, help="new destination file path (never overwrites)")
    dl.add_argument("--max-bytes", type=int, default=None)
    dl.add_argument("--timeout", type=float, default=600)
    dl.add_argument("--allow-private", action="store_true")
    dl.add_argument("--json", action="store_true")
    dl.set_defaults(fn=_download)
    s = sub.add_parser("search", help="a web search through Gorilla.Web when installed, else the Gorilla OpenCode engines")
    s.add_argument("query")
    s.add_argument("--engine", help="brave, ecosia, mojeek or marginalia (default: in that order)")
    s.add_argument("-n", type=int, default=10)
    s.add_argument("--timeout", type=float, default=30)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=_search)
    d = sub.add_parser("doctor", help="the browsers found, how each is driven, what cannot be and the one step to fix it")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=_doctor)
    a = p.parse_args(argv)
    return a.fn(a)
