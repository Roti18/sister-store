"""Cek statis FR-01: tidak ada import HTTP di distristore/{rpc,chord,storage,mpi}. Exit 0 = lulus."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {"http", "urllib", "requests", "flask", "aiohttp", "xmlrpc", "pickle", "sqlite3"}
DIRS = ["rpc", "chord", "storage", "mpi"]


def violations(root: Path = ROOT) -> list[str]:
    bad = []
    for d in DIRS:
        for p in (root / "distristore" / d).rglob("*.py"):
            for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module]
                for n in names:
                    if n.split(".")[0] in FORBIDDEN:
                        bad.append(f"{p.relative_to(root)}:{node.lineno} import {n}")
    return bad


def main() -> int:
    bad = violations()
    for b in bad:
        print("TERLARANG:", b)
    print("check_no_http:", "GAGAL" if bad else "lulus")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
