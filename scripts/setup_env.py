"""Setup .venv (prompt 12). Satu-satunya skrip yang boleh jalan di luar venv: tugasnya membuat venv.

Pakai: python scripts/setup_env.py [--no-dev] [--recreate]
Semua pip dijalankan lewat interpreter venv dengan PIP_REQUIRE_VIRTUALENV=1.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def pip(py: Path, *args: str) -> int:
    env = dict(os.environ, PIP_REQUIRE_VIRTUALENV="1")
    return subprocess.call([str(py), "-m", "pip", *args], env=env)


def install_file(py: Path, req: Path) -> list[str]:
    """Pasang per baris agar kegagalan satu paket (mis. mpi4py tanpa MPI sistem) tidak menggagalkan semuanya."""
    failed = []
    for line in req.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            if pip(py, "install", line) != 0:
                failed.append(line)
    return failed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-dev", action="store_true")
    ap.add_argument("--recreate", action="store_true")
    a = ap.parse_args()

    if sys.version_info < (3, 11):
        print("Python >= 3.11 dibutuhkan.")
        return 1
    mpi = shutil.which("mpiexec") or shutil.which("mpirun")
    if not mpi:
        print("[info] MPI sistem belum ada. Install manual (saya tidak menginstalnya):\n"
              "  Ubuntu/Debian: sudo apt install openmpi-bin libopenmpi-dev\n"
              "  macOS: brew install open-mpi\n  Windows: install MS-MPI (runtime + SDK)\n"
              "  Tanpa MPI, job batch otomatis mode lokal.")
    if a.recreate and VENV.exists():
        shutil.rmtree(VENV)
    if not VENV.exists():
        venv.create(VENV, with_pip=True)
    py = venv_python()
    pip(py, "install", "--upgrade", "pip")
    failed = install_file(py, ROOT / "requirements.txt")
    if not a.no_dev:
        failed += install_file(py, ROOT / "requirements-dev.txt")
    freeze = subprocess.run([str(py), "-m", "pip", "freeze"], capture_output=True, text=True,
                            env=dict(os.environ, PIP_REQUIRE_VIRTUALENV="1"))
    (ROOT / "requirements.lock.txt").write_text(freeze.stdout)
    ok = subprocess.call([str(py), "-c", "import sys,flask; assert sys.prefix!=sys.base_prefix"]) == 0
    mp = subprocess.call([str(py), "-c", "import mpi4py"], stderr=subprocess.DEVNULL) == 0
    print(f"\nvenv: {VENV}\nflask di venv: {'OK' if ok else 'GAGAL'}\nmpi4py: {'OK' if mp else 'tidak terpasang (mode lokal)'}")
    if failed:
        print("paket gagal:", ", ".join(failed))
    print(f"\nLangkah berikutnya: {py} scripts/launch_cluster.py start --nodes 4")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
