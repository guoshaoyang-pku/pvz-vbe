#!/usr/bin/env python3
"""Build, binary integrity, and BYO asset smoke check for PvZ-Portable."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_DIR = ROOT / "external" / "PvZ-Portable"
BUILD_DIR = ROOT / "build" / "pvz-portable"
BINARY = BUILD_DIR / "pvz-portable"


def run_cmd(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def find_pak() -> dict[str, object]:
    candidates = [
        BUILD_DIR / "main.pak",
        ROOT / "local_assets" / "pvz" / "main.pak",
        ROOT / "main.pak",
        Path.home() / "Library" / "Application Support" / "io.github.wszqkzqk" / "PvZPortable" / "main.pak",
        ROOT.parent / "open-tas-bench" / "local_assets" / "pvz" / "main.pak",
    ]
    found = [str(p) for p in candidates if p.is_file()]
    props_found = [str(p.parent / "properties") for p in candidates if (p.parent / "properties").is_dir()]
    return {"main_pak": found[0] if found else None, "properties_dir": props_found[0] if props_found else None, "checked": [str(p) for p in candidates]}


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-check PvZ-Portable build and BYO assets.")
    parser.add_argument("--require-pak", action="store_true", help="Exit 2 if BYO main.pak is missing.")
    args = parser.parse_args()

    result: dict[str, object] = {
        "repo_exists": REPO_DIR.is_dir(),
        "repo_commit": None,
        "binary_exists": BINARY.is_file(),
        "binary_executable": os.access(BINARY, os.X_OK) if BINARY.is_file() else False,
        "binary_size_bytes": BINARY.stat().st_size if BINARY.is_file() else 0,
        "file_info": None,
        "linked_libs": [],
        "assets": find_pak(),
        "status": "unknown",
    }

    if REPO_DIR.is_dir():
        rc, out = run_cmd(["git", "-C", str(REPO_DIR), "rev-parse", "HEAD"])
        if rc == 0:
            result["repo_commit"] = out

    if BINARY.is_file():
        rc, out = run_cmd(["file", str(BINARY)])
        if rc == 0:
            result["file_info"] = out
        rc, out = run_cmd(["otool", "-L", str(BINARY)])
        if rc == 0:
            result["linked_libs"] = [line.strip() for line in out.splitlines()[1:] if line.strip()]

    has_bin = bool(result["binary_exists"] and result["binary_executable"])
    has_pak = bool(result["assets"]["main_pak"])  # type: ignore[index]

    if not has_bin:
        result["status"] = "FAIL_BINARY_MISSING"
        print(json.dumps(result, indent=2))
        return 1

    if not has_pak and args.require_pak:
        result["status"] = "BLOCKED_MISSING_MAIN_PAK"
        print(
            "ERROR: BYO game asset main.pak not found locally. "
            "Place a legally purchased PvZ GOTY main.pak and properties/ folder in "
            f"{BUILD_DIR} or {ROOT / 'local_assets' / 'pvz'}.",
            file=sys.stderr,
        )
        print(json.dumps(result, indent=2))
        return 2

    result["status"] = "READY_FULL" if has_pak else "READY_BUILD_ONLY_MISSING_MAIN_PAK"
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
