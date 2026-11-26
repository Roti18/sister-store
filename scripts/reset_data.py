"""Hapus isi DS_DATA_DIR dan DS_LOG_DIR (hanya dengan --yes dan hanya di dalam root proyek)."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from distristore.common.venv_guard import ensure_venv  # noqa: E402

ensure_venv()

from distristore.common.config import Config  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    cfg = Config.from_env()
    targets = [cfg.data_path, cfg.log_path]
    for t in targets:
        if ROOT not in t.resolve().parents:
            print(f"ditolak: {t} di luar root proyek")
            return 1
    if not a.yes:
        print("akan menghapus isi:", *targets, "\nulangi dengan --yes")
        return 1
    for t in targets:
        if t.exists():
            for p in t.iterdir():
                shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    print("data & log dibersihkan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
