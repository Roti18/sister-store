"""Venv guard (kontrak §2 butir 5): keluar kode 2 bila bukan di virtualenv. Tanpa bypass."""
from __future__ import annotations

import sys


def ensure_venv() -> None:
    if sys.prefix == sys.base_prefix:
        sys.stderr.write("[DistriStore] Dijalankan di luar .venv. Jalankan: python scripts/setup_env.py, "
                         "lalu pakai .venv/bin/python (Windows: .venv\\Scripts\\python.exe).\n")
        sys.exit(2)
