"""One list of model names and their spellings (G10.5, owner 2026-12-10). The data is modelnames.yaml.

    resolve(name)      -> {"id", "short", "family", "agent", "exception", "aliases"} or None: the full id
                          (claude-opus-5-5), the short id (opus-5-5), the family (opus) or an alias, any case
    canonical(name)    -> the canonical id, or the name unchanged when it is not in the list (a local or other model)
    same(a, b)         -> True when both spellings name the same model (a bare family matches every model in it)
    spellings(entry)   -> [id, short, family, *aliases]: every name a command must accept for this entry
    entries()          -> every entry, in file order
    exception_keys()   -> the short ids the owner's `models allow` covers (exception: true)
    helper()           -> the helper model id a standing worker choice pairs with
    shown(name)        -> "claude-opus-5-5 (opus-5-5, opus)" for messages

Every command that takes a model name calls resolve() first, so no command refuses a spelling another one accepts.
"""
import re
from pathlib import Path

DATA = Path(__file__).with_name("modelnames.yaml")
_CACHE = {}
_TAIL = re.compile(r"\[[^\]]*\]$")            # claude-opus-5-5[1m]: a context-size marker, not part of the name


def load(path=None):
    p = Path(path or DATA)
    key = str(p)
    if key not in _CACHE:
        import yaml                            # lazily: the pre-tool hook imports this module
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if not isinstance(d.get("models"), dict) or not d["models"]:
            raise ValueError(f"model names data {p}: lacks models")
        _CACHE[key] = d
    return _CACHE[key]


def _norm(name):
    return _TAIL.sub("", str(name or "").strip().lower()).strip()


def entries(data=None):
    out = []
    for mid, e in (data or load())["models"].items():
        e = dict(e or {})
        out.append({"id": str(mid).lower(), "short": str(e.get("short") or mid).lower(),
                    "family": str(e.get("family") or "").lower(), "agent": str(e.get("agent") or ""),
                    "exception": bool(e.get("exception")),
                    "aliases": [str(a).lower() for a in e.get("aliases") or ()]})
    return out


def spellings(entry):
    seen = []
    for s in [entry["id"], entry["short"], entry["family"], *entry["aliases"]]:
        if s and s not in seen:
            seen.append(s)
    return seen


def resolve(name, data=None):
    n = _norm(name)
    if not n:
        return None
    es = entries(data)
    for e in es:                                   # exact id, short or alias first
        if n in (e["id"], e["short"]) or n in e["aliases"]:
            return e
    for e in es:                                   # a bare family: the first (newest) entry of that family
        if n == e["family"]:
            return e
    return None


def canonical(name, data=None):
    e = resolve(name, data)
    return e["id"] if e else str(name or "").strip()


def is_family(name, data=None):
    n = _norm(name)
    return bool(n) and any(n == e["family"] for e in entries(data))


def same(a, b, data=None):
    """Both spellings name the same model. A bare family on either side matches any model of that family."""
    ea, eb = resolve(a, data), resolve(b, data)
    if ea is None or eb is None:
        return _norm(a) == _norm(b) and bool(_norm(a))
    if ea["id"] == eb["id"]:
        return True
    return ea["family"] == eb["family"] and (is_family(a, data) or is_family(b, data))


def exception_keys(data=None):
    return [e["short"] for e in entries(data) if e["exception"]]


def helper(data=None):
    return str((data or load()).get("helper") or "claude-haiku-5-5")


def shown(name, data=None):
    e = resolve(name, data)
    if not e:
        return str(name or "")
    return f"{e['id']} ({e['short']}, {e['family']})"
