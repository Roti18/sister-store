"""Entry point storage node: python -m distristore.storage --index 0 [--join host:port]."""
from __future__ import annotations

from ..common.venv_guard import ensure_venv

ensure_venv()

import argparse  # noqa: E402
import logging  # noqa: E402
import signal  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402

from ..chord.finger_table import NodeRef  # noqa: E402
from ..common.config import Config  # noqa: E402
from ..common.ids import even_node_id, node_id_for  # noqa: E402
from ..common.logging_setup import setup  # noqa: E402
from .node_server import StorageNode  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(prog="distristore.storage")
    ap.add_argument("--index", type=int, required=True)
    ap.add_argument("--port", type=int)
    ap.add_argument("--join", help="host:port node bootstrap")
    ap.add_argument("--data-dir")
    ap.add_argument("--node-count", type=int)
    a = ap.parse_args()
    cfg = Config.from_env()
    port = a.port or cfg.node_base_port + a.index
    setup(f"node_{port}", cfg)
    join = None
    if a.join:
        h, p = a.join.rsplit(":", 1)
        # id bootstrap tidak perlu akurat: hanya host:port dipakai untuk RPC
        join = NodeRef(0, h, int(p))
    node = StorageNode(cfg, a.index, join, a.node_count, a.port, a.data_dir)
    try:
        node.start()
    except OSError as e:
        logging.error("gagal bind port %d: %s", port, e)
        return 3
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())
    stop.wait()
    node.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
