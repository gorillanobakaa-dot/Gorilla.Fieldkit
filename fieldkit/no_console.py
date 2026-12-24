"""Cross-language static no-console spawn gate for Python, Rust, and Go.

On Windows, starting a console child process without DETACHED_PROCESS (0x0000_0008) or CREATE_NO_WINDOW (0x0800_0000)
from a console-less parent allocates a conhost.exe / Windows Terminal window. This module enforces:
  1. Python (fieldkit/**/*.py): AST gate routing subprocess/os calls through fieldkit.proc.
  2. Rust (rust/*/src/**/*.rs or **/*.rs): no raw Command::new outside a #[cfg(windows)] creation_flags helper.
  3. Go (**/*.go): no raw exec.Command / exec.CommandContext without Windows SysProcAttr / HideWindow / CreationFlags.
Every intentional exception (interactive terminal, POSIX-only branch) must be listed in proc_allow.yaml with a reason.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml

SUB_FNS = {"run", "Popen", "check_output", "check_call", "call", "getoutput", "getstatusoutput"}
OS_FNS = {"system", "startfile", "popen", "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe"}
SKIP_OS = {"startfile"}  # opens a document in its viewer; creates no console
WT_NAMES = {"wt", "wt.exe", "windowsterminal", "windowsterminal.exe"}
_CNC_NAME = "CREATE_" + "NEW_CONSOLE"
_DET_NAME = "DETACHED" + "_PROCESS"
SKIP_DIRS = {".git", ".claude", "dist", "vendor", "node_modules", "target", "__pycache__", ".venv", "venv"}

_RUST_FLAGS_RE = re.compile(r"(DETACHED_PROCESS|CREATE_NO_WINDOW|0x0*8\b|0x0*0000_?0008\b|0x0*800_?0000\b)")
_RUST_CMD_RE = re.compile(r"\b(?:std\s*::\s*process\s*::\s*)?Command\s*::\s*new\s*\(")
_RUST_NEW_CONSOLE_RE = re.compile(r"\b(?:CREATE_NEW_CONSOLE|0x0*0000_?0010\b)\b")
_RUST_FN_RE = re.compile(r"\bfn\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_RUST_WIN_CFG_RE = re.compile(r'#\[\s*cfg\s*\(\s*(?:target_os\s*=\s*"windows"|windows)\s*\)\s*\]')

_GO_EXEC_RE = re.compile(r"\bexec\s*\.\s*(CommandContext|Command)\s*\(")
_GO_FUNC_RE = re.compile(r"\bfunc\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_GO_ASSIGN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?::=|=)\s*exec\s*\.\s*(?:CommandContext|Command)\s*\(")
_GO_SYSPROC_RE = re.compile(r"\bSysProcAttr\b[\s\S]{0,200}?\b(?:HideWindow\s*:\s*true|CreationFlags\b)")
_GO_NONWIN_SUFFIX = ("_test.go", "_unix.go", "_linux.go", "_darwin.go", "_freebsd.go", "_other.go")


def _new_console_ref(node):
    """True for a Python AST node referencing CREATE_NEW_CONSOLE or Windows Terminal wt.exe."""
    if isinstance(node, ast.Name) and node.id == _CNC_NAME:
        return True
    if isinstance(node, ast.Attribute) and node.attr == _CNC_NAME:
        return True
    if isinstance(node, ast.Constant) and node.value == _CNC_NAME:
        return True
    if isinstance(node, (ast.List, ast.Tuple)) and node.elts and isinstance(node.elts[0], ast.Constant):
        v = str(node.elts[0].value).replace("\\", "/").rsplit("/", 1)[-1].lower()
        return v in WT_NAMES
    return False


def _detached_ref(ch, parent, lines) -> bool:
    """True for DETACHED_PROCESS by name, or written as 0x00000008. A program started with it has no console, so each
    program it starts opens a window (2026-12-08); fieldkit.proc.BACKGROUND is the flag for one that starts others."""
    if _DET_NAME in (getattr(ch, "id", None), getattr(ch, "attr", None)):
        return True
    if not isinstance(ch, ast.Constant):
        return False
    if ch.value == _DET_NAME:
        return True
    if isinstance(parent, (ast.Call, ast.Tuple)):           # another API's 8: a pipe mode, a table of access rights
        return False
    return type(ch.value) is int and ch.value == 8 and lines[ch.lineno - 1].encode("utf-8")[ch.col_offset:].startswith(b"0x00000008")


def import_aliases(tree, modules):
    """-> ({local name: module}, {local name: (module, name)}) for the imports of `modules`; one alias map for the gates."""
    mods, froms = {}, {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name in modules:
                    mods[a.asname or a.name] = a.name
        elif isinstance(n, ast.ImportFrom) and n.module in modules:
            for a in n.names:
                froms[a.asname or a.name] = (n.module, a.name)
    return mods, froms


def scan_python_source(src: str, rel: str) -> list[tuple[str, int]]:
    """-> [(key, lineno)] for every raw process-starting call in one Python module's source (pure)."""
    tree = ast.parse(src)
    lines = src.splitlines()
    mods, froms = import_aliases(tree, ("subprocess", "os"))
    hits: list[tuple[str, int]] = []
    call_funcs = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    compared = {
        id(o)
        for n in ast.walk(tree)
        if isinstance(n, ast.Compare) and all(isinstance(op, (ast.Is, ast.IsNot)) for op in n.ops)
        for o in [n.left, *n.comparators]
    }

    def walk(node, fn):
        for ch in ast.iter_child_nodes(node):
            name = ch.name if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
            if isinstance(ch, ast.Call):
                f, callee = ch.func, None
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in mods:
                    m = mods[f.value.id]
                    if (m == "subprocess" and f.attr in SUB_FNS) or (m == "os" and f.attr in OS_FNS - SKIP_OS):
                        callee = f"{m}.{f.attr}"
                elif isinstance(f, ast.Name) and f.id in froms:
                    m, a = froms[f.id]
                    if (m == "subprocess" and a in SUB_FNS) or (m == "os" and a in OS_FNS - SKIP_OS):
                        callee = f"{m}.{a}"
                if callee:
                    hits.append((f"{rel}:{fn}:{callee}", ch.lineno))
            if (
                isinstance(ch, ast.Attribute)
                and id(ch) not in call_funcs
                and id(ch) not in compared
                and isinstance(ch.value, ast.Name)
                and mods.get(ch.value.id) == "subprocess"
                and ch.attr in SUB_FNS
            ):
                hits.append((f"{rel}:{fn}:subprocess.{ch.attr}", ch.lineno))
            if _new_console_ref(ch):
                hits.append((f"{rel}:{fn}:CREATE_NEW_CONSOLE", ch.lineno))
            if _detached_ref(ch, node, lines):
                hits.append((f"{rel}:{fn}:{_DET_NAME}", ch.lineno))
            walk(ch, name)

    walk(tree, "<module>")
    return hits


def _strip_comments_and_strings(src: str, *, rust: bool) -> str:
    """Replace comments and string literals with spaces while preserving newlines (1:1 line mapping)."""
    out: list[str] = []
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.extend("  ")
            i += 2
            depth = 1
            while i < n and depth > 0:
                if rust and src[i : i + 2] == "/*":
                    depth += 1
                    out.extend("  ")
                    i += 2
                elif src[i : i + 2] == "*/":
                    depth -= 1
                    out.extend("  ")
                    i += 2
                else:
                    out.append("\n" if src[i] == "\n" else " ")
                    i += 1
            continue
        if rust and ch in ("r", "b") and (
            (ch == "r" and (nxt == '"' or nxt == "#"))
            or (ch == "b" and nxt == "r" and i + 2 < n and src[i + 2] in ('"', "#"))
        ):
            j = i + (2 if ch == "b" else 1)
            hashes = 0
            while j < n and src[j] == "#":
                hashes += 1
                j += 1
            if j < n and src[j] == '"':
                out.extend(" " * (j - i + 1))
                i = j + 1
                end_pat = '"' + ("#" * hashes)
                while i < n:
                    if src.startswith(end_pat, i):
                        out.extend(" " * len(end_pat))
                        i += len(end_pat)
                        break
                    out.append("\n" if src[i] == "\n" else " ")
                    i += 1
                continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                c = src[i]
                if c == "\\":
                    out.append(" ")
                    i += 1
                    if i < n:
                        out.append("\n" if src[i] == "\n" else " ")
                        i += 1
                    continue
                out.append("\n" if c == "\n" else " ")
                i += 1
                if c == '"':
                    break
            continue
        if not rust and ch == "`":
            out.append(" ")
            i += 1
            while i < n:
                c = src[i]
                out.append("\n" if c == "\n" else " ")
                i += 1
                if c == "`":
                    break
            continue
        if ch == "'":
            if rust and i + 1 < n and (src[i + 1].isalpha() or src[i + 1] == "_") and (i + 2 >= n or src[i + 2] != "'"):
                out.append(ch)
                i += 1
                continue
            out.append(" ")
            i += 1
            while i < n:
                c = src[i]
                if c == "\\":
                    out.append(" ")
                    i += 1
                    if i < n:
                        out.append("\n" if src[i] == "\n" else " ")
                        i += 1
                    continue
                out.append("\n" if c == "\n" else " ")
                i += 1
                if c == "'":
                    break
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _line_of(src: str, pos: int) -> int:
    return src.count("\n", 0, pos) + 1


def _brace_end(src: str, open_pos: int) -> int:
    depth = 0
    for i in range(open_pos, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(src) - 1


def _rust_test_spans(src: str) -> list[tuple[int, int]]:
    """Return [(start, end)] character spans of #[cfg(test)] items."""
    spans: list[tuple[int, int]] = []
    for m in re.finditer(r"#\[\s*cfg\s*\(\s*test\s*\)\s*\]", src):
        brace = src.find("{", m.end())
        semi = src.find(";", m.end())
        if brace == -1 or (semi != -1 and semi < brace):
            continue
        spans.append((m.start(), _brace_end(src, brace)))
    return spans


def _in_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(a <= pos <= b for a, b in spans)


def _rust_fn_blocks(cleaned: str) -> list[tuple[str, int, int]]:
    """Return [(name, body_start, body_end)] for Rust functions."""
    blocks: list[tuple[str, int, int]] = []
    for m in _RUST_FN_RE.finditer(cleaned):
        brace = cleaned.find("{", m.end())
        semi = cleaned.find(";", m.end())
        if brace == -1 or (semi != -1 and semi < brace):
            continue
        blocks.append((m.group(1), m.start(), _brace_end(cleaned, brace)))
    return blocks


def _is_valid_rust_helper(fn_name: str, fn_src: str, file_src: str) -> bool:
    if fn_name != "command":
        return False
    if not _RUST_WIN_CFG_RE.search(fn_src) or ".creation_flags(" not in fn_src:
        return False
    if _DET_NAME in fn_src or "CREATE_NO_WINDOW" in fn_src:
        return bool(
            re.search(r"0x0*0000_?0008\b|0x0*8\b", file_src)
            or re.search(r"0x0*800_?0000\b", file_src)
        )
    return bool(_RUST_FLAGS_RE.search(fn_src))


def scan_rust_source(src: str, rel: str) -> list[tuple[str, int]]:
    """-> [(key, lineno)] for raw Command::new / CREATE_NEW_CONSOLE in non-test Rust source (pure)."""
    cleaned = _strip_comments_and_strings(src, rust=True)
    test_spans = _rust_test_spans(cleaned)
    fn_blocks = _rust_fn_blocks(cleaned)
    hits: list[tuple[str, int]] = []

    def enclosing(pos: int) -> tuple[str, str]:
        best = ("<module>", cleaned)
        for name, a, b in fn_blocks:
            if a <= pos <= b:
                best = (name, cleaned[a : b + 1])
        return best

    for m in _RUST_CMD_RE.finditer(cleaned):
        if _in_spans(m.start(), test_spans):
            continue
        fn_name, fn_src = enclosing(m.start())
        if _is_valid_rust_helper(fn_name, fn_src, cleaned):
            continue
        hits.append((f"{rel}:{fn_name}:Command::new", _line_of(src, m.start())))

    for m in _RUST_NEW_CONSOLE_RE.finditer(cleaned):
        if _in_spans(m.start(), test_spans):
            continue
        fn_name, _ = enclosing(m.start())
        hits.append((f"{rel}:{fn_name}:CREATE_NEW_CONSOLE", _line_of(src, m.start())))
    return hits


def _go_skips_windows(src: str, rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    if low.endswith(_GO_NONWIN_SUFFIX):
        return True
    for line in src.splitlines()[:25]:
        s = line.strip()
        if not s:
            continue
        if s.startswith("//go:build"):
            expr = s[len("//go:build") :].strip()
            if "!windows" in expr or (
                any(osn in expr for osn in ("linux", "darwin", "unix", "freebsd")) and "windows" not in expr
            ):
                return True
        elif s.startswith("// +build"):
            expr = s[len("// +build") :].strip()
            if "!windows" in expr or (
                any(osn in expr for osn in ("linux", "darwin", "unix", "freebsd")) and "windows" not in expr
            ):
                return True
        elif not s.startswith("//"):
            break
    return False


def _go_func_blocks(cleaned: str) -> list[tuple[str, int, int]]:
    blocks: list[tuple[str, int, int]] = []
    for m in _GO_FUNC_RE.finditer(cleaned):
        brace = cleaned.find("{", m.end())
        if brace == -1:
            continue
        blocks.append((m.group(1), m.start(), _brace_end(cleaned, brace)))
    return blocks


def _go_sysproc_helpers(go_cleaned_files: list[str]) -> set[str]:
    """Discover Go functions in the repo that configure SysProcAttr (HideWindow/CreationFlags) on an *exec.Cmd."""
    helpers: set[str] = set()
    for cleaned in go_cleaned_files:
        for name, a, b in _go_func_blocks(cleaned):
            body = cleaned[a : b + 1]
            if _GO_SYSPROC_RE.search(body):
                helpers.add(name)
    return helpers


def _go_call_protected(fn_body: str, call_pos_in_fn: int, helpers: set[str]) -> bool:
    """True when this exec.Command/CommandContext call configures Windows SysProcAttr or passes cmd to a helper."""
    line_start = fn_body.rfind("\n", 0, call_pos_in_fn) + 1
    line_end = fn_body.find("\n", call_pos_in_fn)
    if line_end == -1:
        line_end = len(fn_body)
    stmt = fn_body[line_start:line_end]
    m_assign = _GO_ASSIGN_RE.search(stmt)
    if m_assign:
        var = m_assign.group(1)
        tail = fn_body[line_end:]
        if re.search(rf"\b{re.escape(var)}\s*\.\s*SysProcAttr\b", tail):
            return True
        for h in helpers:
            if re.search(rf"\b{re.escape(h)}\s*\([^)]*\b{re.escape(var)}\b", tail):
                return True
        return False
    # Wrapped directly: helper(exec.Command(...))
    prefix = stmt[: call_pos_in_fn - line_start]
    for h in helpers:
        if re.search(rf"\b{re.escape(h)}\s*\(\s*$", prefix):
            return True
    # Function itself sets SysProcAttr before returning an *exec.Cmd
    if "return " in stmt and _GO_SYSPROC_RE.search(fn_body):
        return True
    return False


def scan_go_source(src: str, rel: str, helpers: set[str] | None = None) -> list[tuple[str, int]]:
    """-> [(key, lineno)] for raw exec.Command / exec.CommandContext without Windows SysProcAttr (pure)."""
    if _go_skips_windows(src, rel):
        return []
    cleaned = _strip_comments_and_strings(src, rust=False)
    fn_blocks = _go_func_blocks(cleaned)
    helper_names = set(helpers or ()) | _go_sysproc_helpers([cleaned])
    hits: list[tuple[str, int]] = []
    for m in _GO_EXEC_RE.finditer(cleaned):
        fn_name, a, b = "<module>", 0, len(cleaned) - 1
        for name, fa, fb in fn_blocks:
            if fa <= m.start() <= fb:
                fn_name, a, b = name, fa, fb
        fn_body = cleaned[a : b + 1]
        if _go_call_protected(fn_body, m.start() - a, helper_names):
            continue
        hits.append((f"{rel}:{fn_name}:exec.{m.group(1)}", _line_of(src, m.start())))
    return hits


def load_allow(path: str | Path) -> dict[str, str]:

    p = Path(path)
    if not p.is_file():
        return {}
    data = load_yaml(p.read_text(encoding="utf-8")) or {}
    return {k: str(v) for k, v in (data.get("allow") or {}).items() if str(v or "").strip()}


def _iter_files(root: Path, suffix: str):
    for p in sorted(root.rglob(f"*{suffix}")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        yield p


def scan_tree(
    root: str | Path,
    allow: dict[str, str] | None = None,
    languages: tuple[str, ...] = ("python", "rust", "go"),
    only: set[str] | None = None,
) -> tuple[list[str], list[str]]:
    """-> (new hits, stale allow keys) across Python, Rust, and Go under root.

    only: the repository paths to read (the files a push changed); None walks the whole tree. A Python or Rust finding
    belongs to one file. Go helpers are shared between files, so one changed Go file reads every Go file. A stale key is
    then reported for the files that were read (a deleted file among them counts)."""
    root = Path(root)

    def listed(base: Path, suffix: str):
        if only is None:
            return _iter_files(base, suffix)
        return [root / r for r in sorted(only) if r.endswith(suffix) and (root / r).is_file()
                and (base == root or r.startswith(base.relative_to(root).as_posix() + "/"))
                and not any(part in SKIP_DIRS for part in Path(r).parts)]

    if allow is None:
        allow_path = root / "fieldkit" / "proc_allow.yaml"
        if not allow_path.is_file():
            allow_path = root / "proc_allow.yaml"
        allow = load_allow(allow_path)

    new: list[str] = []
    seen: set[str] = set()

    if "python" in languages and (root / "fieldkit").is_dir():
        for p in listed(root / "fieldkit", ".py"):
            rel = p.relative_to(root).as_posix()
            if rel == "fieldkit/proc.py":
                continue
            for key, line in scan_python_source(p.read_text(encoding="utf-8-sig"), rel):
                seen.add(key)
                if key not in allow:
                    new.append(f"{key} (line {line})")

    if "rust" in languages:
        rust_root = root / "rust" if (root / "rust").is_dir() else root
        for p in listed(rust_root, ".rs"):
            rel = p.relative_to(root).as_posix()
            parts = Path(rel).parts
            if "tests" in parts or rel.endswith("_test.rs"):
                continue
            for key, line in scan_rust_source(p.read_text(encoding="utf-8-sig", errors="replace"), rel):
                seen.add(key)
                if key not in allow:
                    new.append(f"{key} (line {line})")

    if "go" in languages and (only is None or any(r.endswith(".go") for r in only)):
        go_files = list(_iter_files(root, ".go"))
        go_texts = [(p, p.read_text(encoding="utf-8-sig", errors="replace")) for p in go_files]
        helpers = _go_sysproc_helpers([_strip_comments_and_strings(t, rust=False) for _, t in go_texts])
        for p, text in go_texts:
            rel = p.relative_to(root).as_posix()
            for key, line in scan_go_source(text, rel, helpers=helpers):
                seen.add(key)
                if key not in allow:
                    new.append(f"{key} (line {line})")

    go_all = only is not None and any(r.endswith(".go") for r in only)
    return new, sorted(k for k in set(allow) - seen
                       if only is None or k.split(":", 1)[0] in only or (go_all and k.split(":", 1)[0].endswith(".go")))


#: a change to one of these judges every file again: the gate's own program and its allowances
WHOLE = ("fieldkit/proc_allow.yaml", "proc_allow.yaml", "fieldkit/no_console.py")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fieldkit no-console", description="Static no-console spawn gate (Python, Rust, Go)")
    ap.add_argument("repo", nargs="?", default=".", help="repository root to scan (default: .)")
    ap.add_argument("--allow", default=None, help="optional YAML allowlist path")
    ap.add_argument("--changed", default=None, metavar="LIST",
                    help="read only the files named in LIST, one repository path a line (the push gate gives it)")
    ap.add_argument("--json", action="store_true", help="output JSON")
    ns = ap.parse_args(argv)
    allow = load_allow(ns.allow) if ns.allow else None
    only = None
    if ns.changed:
        from .method.shippreflight import read_changed
        only = read_changed(ns.changed, WHOLE)
    new, stale = scan_tree(ns.repo, allow=allow, only=only)
    if ns.json:
        print(json.dumps({"repo": str(Path(ns.repo).resolve()), "new": new, "stale": stale, "ok": not new and not stale}, indent=2))
    else:
        print(f"no-console scan: {len(new)} finding(s), {len(stale)} stale allowlist entry(s)")
        for item in new:
            print(f"  FAIL  {item}")
        for item in stale:
            print(f"  STALE {item}")
    return 0 if not new and not stale else 1


if __name__ == "__main__":
    sys.exit(main())
