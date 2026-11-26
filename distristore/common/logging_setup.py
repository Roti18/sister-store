"""Setup logging: stdout + file logs/<name>.log. Format: ts level name msg."""
from __future__ import annotations

import logging
import sys

from .config import Config


def setup(name: str, cfg: Config, to_file: bool = True) -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, cfg.log_level.upper(), logging.INFO))
    fmt = logging.Formatter("%(asctime)s %(levelname)s " + name + " %(message)s")
    for h in list(root.handlers):
        root.removeHandler(h)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)
    if to_file:
        cfg.log_path.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(cfg.log_path / f"{name}.log", encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
