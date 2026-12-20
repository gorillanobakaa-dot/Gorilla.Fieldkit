#!/usr/bin/env python3
"""Prepare a disposable, offline Windows Sandbox for untrusted agent work.

This launcher does not run an agent on the host. It makes a filtered copy of
one source tree, copies the selected GEMINI.md as reference material, and
creates a Windows Sandbox configuration that exposes that bundle read-only.
There is deliberately no writable host share and no network option.
"""

from __future__ import annotations

from fieldkit import proc as fkproc

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_RULES = Path.home() / ".gemini" / "GEMINI.md"
MAX_FILES = 50_000
MAX_ENTRIES = 100_000
MAX_BYTES = 2 * 1024 * 1024 * 1024

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".gemini", ".codex", ".ssh", ".aws",
    ".azure", ".gnupg", ".docker", ".kube", ".terraform", ".npm",
    ".cargo", ".antigravity", ".venv", "venv", "env", "node_modules",
    "__pycache__", ".tox", ".mypy_cache", ".pytest_cache", "target",
    "dist", "build",
}
SENSITIVE_NAMES = {
    ".npmrc", ".pypirc", ".netrc", "credentials", "credentials.json",
    "secrets", "secrets.json", "id_rsa", "id_ed25519", "known_hosts",
}
SENSITIVE_SUFFIXES = {
    ".pem", ".key", ".p12", ".pfx", ".ppk", ".kdbx", ".jks",
    ".keystore", ".cookie",
}


class HarnessError(Exception):
    """An input or platform condition that prevents a safe run."""


def is_reparse_point(st: os.stat_result) -> bool:
    attr = getattr(st, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(attr & reparse_flag)


def skip_reason(name: str, is_dir: bool) -> str | None:
    lower = name.lower()
    if is_dir and lower in SKIP_DIRS:
        return "excluded_directory"
    if not is_dir:
        if lower.startswith(".env"):
            return "environment_file"
        if lower in SENSITIVE_NAMES:
            return "credential_named_file"
        if Path(lower).suffix in SENSITIVE_SUFFIXES:
            return "credential_file_suffix"
        if any(word in lower for word in ("secret", "credential", "password", "token", "cookie")):
            return "credential_named_file"
    return None


def copy_file_and_hash(source: Path, target: Path, expected_size: int) -> tuple[int, str]:
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    copied = 0
    with source.open("rb") as src, target.open("xb") as dst:
        before = os.fstat(src.fileno())
        if not stat.S_ISREG(before.st_mode) or is_reparse_point(before):
            raise HarnessError(f"Refusing non-regular or reparse-point file: {source.name}")
        while True:
            block = src.read(1024 * 1024)
            if not block:
                break
            dst.write(block)
            digest.update(block)
            copied += len(block)
        after = os.fstat(src.fileno())
    if copied != expected_size or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
        target.unlink(missing_ok=True)
        raise HarnessError(f"Source changed while being staged: {source.name}")
    return copied, digest.hexdigest()


def copy_workspace(source_root: Path, target_root: Path) -> dict[str, Any]:
    """Copy regular files only; never follow symlinks, junctions, or reparse points."""
    target_root.mkdir(parents=True)
    stack: list[tuple[Path, Path]] = [(source_root, target_root)]
    skipped: Counter[str] = Counter()
    inventory: list[dict[str, Any]] = []
    entries_seen = 0
    total_bytes = 0

    while stack:
        src_dir, dst_dir = stack.pop()
        try:
            entries = sorted(os.scandir(src_dir), key=lambda item: item.name.lower())
        except OSError as exc:
            raise HarnessError(f"Cannot read source directory {src_dir.name}: {exc}") from exc

        for entry in entries:
            entries_seen += 1
            if entries_seen > MAX_ENTRIES:
                raise HarnessError(f"Source exceeds the {MAX_ENTRIES:,} entry safety limit")
            rel = Path(entry.name)
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError as exc:
                raise HarnessError(f"Cannot inspect source entry {entry.name}: {exc}") from exc

            if entry.is_symlink() or is_reparse_point(st):
                skipped["symlink_or_reparse_point"] += 1
                continue

            is_dir = stat.S_ISDIR(st.st_mode)
            reason = skip_reason(entry.name, is_dir)
            if reason:
                skipped[reason] += 1
                continue

            src_path = Path(entry.path)
            dst_path = dst_dir / rel
            if is_dir:
                dst_path.mkdir()
                stack.append((src_path, dst_path))
                continue

            if not stat.S_ISREG(st.st_mode):
                skipped["non_regular_file"] += 1
                continue
            if len(inventory) >= MAX_FILES:
                raise HarnessError(f"Source exceeds the {MAX_FILES:,} file safety limit")
            if total_bytes + st.st_size > MAX_BYTES:
                raise HarnessError(f"Source exceeds the {MAX_BYTES // (1024 * 1024 * 1024)} GiB safety limit")

            copied, digest = copy_file_and_hash(src_path, dst_path, st.st_size)
            total_bytes += copied
            inventory.append({
                "path": dst_path.relative_to(target_root).as_posix(),
                "bytes": copied,
                "sha256": digest,
            })

    inventory.sort(key=lambda row: row["path"].lower())
    return {
        "files": inventory,
        "file_count": len(inventory),
        "total_bytes": total_bytes,
        "skipped_counts": dict(sorted(skipped.items())),
    }


def validate_rules_file(path: Path) -> Path:
    try:
        resolved = path.resolve(strict=True)
        st = resolved.stat()
    except OSError as exc:
        raise HarnessError(f"Cannot read GEMINI.md rules file: {path}") from exc
    if not stat.S_ISREG(st.st_mode) or is_reparse_point(st):
        raise HarnessError("Rules input must be a regular, non-reparse-point file")
    return resolved


def write_sandbox_config(path: Path, host_input: Path) -> None:
    root = ET.Element("Configuration")
    settings = {
        "VGpu": "Disable",
        "Networking": "Disable",
        "ClipboardRedirection": "Disable",
        "PrinterRedirection": "Disable",
        "AudioInput": "Disable",
        "VideoInput": "Disable",
        "ProtectedClient": "Enable",
    }
    for tag, value in settings.items():
        ET.SubElement(root, tag).text = value

    mapped = ET.SubElement(root, "MappedFolders")
    folder = ET.SubElement(mapped, "MappedFolder")
    ET.SubElement(folder, "HostFolder").text = str(host_input)
    ET.SubElement(folder, "SandboxFolder").text = r"C:\AgentInput"
    ET.SubElement(folder, "ReadOnly").text = "true"

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)


def prepare(args: argparse.Namespace) -> int:
    if sys.platform != "win32":
        raise HarnessError("This harness creates Windows Sandbox configuration and must run on Windows")

    source = Path(args.source).resolve(strict=True)
    if not source.is_dir():
        raise HarnessError("--source must name a directory")
    rules = validate_rules_file(Path(args.rules))
    bundle = Path(args.bundle).expanduser().resolve(strict=False)
    if bundle.exists():
        raise HarnessError(f"Refusing to overwrite an existing bundle: {bundle}")
    if source == bundle or source in bundle.parents or bundle in source.parents:
        raise HarnessError("Bundle and source must be separate, non-nested directories")
    if args.launch and not shutil.which("WindowsSandbox.exe"):
        raise HarnessError("WindowsSandbox.exe was not found; enable the Windows Sandbox feature first")

    bundle.parent.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=f".{bundle.name}.staging-", dir=bundle.parent))
    moved = False
    try:
        input_root = temp_dir / "input"
        workspace_copy = input_root / "workspace"
        reference_dir = input_root / "reference"
        reference_dir.mkdir(parents=True)

        snapshot = copy_workspace(source, workspace_copy)
        rules_bytes, rules_hash = copy_file_and_hash(rules, reference_dir / "GEMINI.md", rules.stat().st_size)

        manifest = {
            "format_version": 1,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "source_label": source.name,
            "workspace": snapshot,
            "rules_reference": {
                "path": "reference/GEMINI.md",
                "bytes": rules_bytes,
                "sha256": rules_hash,
                "enforcement": "reference_only; Windows Sandbox provides the boundary",
            },
            "sandbox_policy": {
                "networking": "disabled",
                "host_mapping": "one read-only staged input folder",
                "writable_host_mappings": 0,
                "clipboard": "disabled",
                "automatic_writeback": False,
            },
        }
        (input_root / "MANIFEST.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        final_input = bundle / "input"
        write_sandbox_config(temp_dir / "agent-session.wsb", final_input)
        os.replace(temp_dir, bundle)
        moved = True

        config_path = bundle / "agent-session.wsb"
        print(f"Prepared: {config_path}")
        print(f"Staged files: {snapshot['file_count']:,} ({snapshot['total_bytes']:,} bytes)")
        print(f"Skipped entries: {sum(snapshot['skipped_counts'].values()):,}")
        print("Enforced settings: network off; host input read-only; clipboard off; no host writeback.")
        print("GEMINI.md is included as reference text; it is not the enforcement mechanism.")
        print("To discard guest changes, close Windows Sandbox and confirm deletion.")

        if args.launch:
            sandbox_exe = shutil.which("WindowsSandbox.exe")
            if not sandbox_exe:
                raise HarnessError("WindowsSandbox.exe disappeared before launch")
            fkproc.Popen([sandbox_exe, str(config_path)], close_fds=True)
            print("Windows Sandbox launched. The harness did not start an agent inside it.")
        return 0
    finally:
        if not moved and temp_dir.exists():
            shutil.rmtree(temp_dir)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stage a project for offline, disposable Windows Sandbox review by an untrusted agent."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare", help="create a read-only Windows Sandbox bundle")
    prepare_parser.add_argument("--source", required=True, help="project folder to copy into the sandbox")
    prepare_parser.add_argument("--rules", default=str(DEFAULT_RULES), help="GEMINI.md reference file")
    prepare_parser.add_argument("--bundle", required=True, help="new output folder; existing folders are refused")
    prepare_parser.add_argument("--launch", action="store_true", help="open Windows Sandbox after preparing the bundle")
    prepare_parser.set_defaults(func=prepare)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except HarnessError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"REFUSED: operating-system error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
