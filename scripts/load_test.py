"""Uji beban: unggah N berkas, warm-up, beban baca acak (80% berkas panas). Keluaran tabel + reports/load_<ts>.json."""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from distristore.common.venv_guard import ensure_venv  # noqa: E402

ensure_venv()

import requests  # noqa: E402


def pct(v: list[float], p: float) -> float:
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p / 100 * len(v)))], 2) if v else 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8080")
    ap.add_argument("--files", type=int, default=50)
    ap.add_argument("--size-kb", type=int, default=64)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--duration", type=int, default=30)
    ap.add_argument("--kill-after", type=int, default=0, help="detik; 0 = tidak membunuh node")
    a = ap.parse_args()

    ids = []
    for i in range(a.files):
        r = requests.post(f"{a.base_url}/api/v1/files", files={"file": (f"load-{i}.bin", os.urandom(a.size_kb * 1024))}, timeout=30)
        r.raise_for_status()
        ids.append(r.json()["file_id"])
    for fid in ids[: max(1, a.files // 5)]:
        requests.get(f"{a.base_url}/api/v1/files/{fid}", timeout=30)
    hot = ids[: max(1, a.files // 5)]

    stop = time.time() + a.duration
    lock = threading.Lock()
    e2e, status = [], {"2xx": 0, "4xx": 0, "5xx": 0}
    by_src: dict[str, list[float]] = {"cache-hit": [], "network-lookup": []}

    if a.kill_after:
        idx = random.randrange(4)
        threading.Timer(a.kill_after, lambda: subprocess.call([sys.executable, str(ROOT / "scripts" / "kill_node.py"),
                                                              "--index", str(idx)])).start()

    def worker():
        rnd = random.Random()
        while time.time() < stop:
            fid = rnd.choice(hot) if rnd.random() < 0.8 else rnd.choice(ids)
            t = time.perf_counter()
            try:
                r = requests.get(f"{a.base_url}/api/v1/files/{fid}", timeout=15)
            except requests.RequestException:
                with lock:
                    status["5xx"] += 1
                continue
            dt = (time.perf_counter() - t) * 1000
            with lock:
                e2e.append(dt)
                status[f"{r.status_code // 100}xx"] = status.get(f"{r.status_code // 100}xx", 0) + 1
                if r.status_code == 200:
                    by_src[r.headers["X-Resolve-Source"]].append(float(r.headers["X-Resolve-Time-Ms"]))

    t0 = time.time()
    with ThreadPoolExecutor(a.concurrency) as ex:
        for _ in range(a.concurrency):
            ex.submit(worker)
    elapsed = time.time() - t0
    hit_ratio = requests.get(f"{a.base_url}/api/v1/metrics", timeout=5).json()["cache"]["hit_ratio"]
    out = {"requests": len(e2e), "rps": round(len(e2e) / elapsed, 1), "e2e_ms": {p: pct(e2e, int(p[1:])) for p in ("p50", "p95", "p99")},
           "resolve_ms": {k: {p: pct(v, int(p[1:])) for p in ("p50", "p95", "p99")} | {"n": len(v)} for k, v in by_src.items()},
           "status": status, "hit_ratio": hit_ratio}
    print(json.dumps(out, indent=2))
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / f"load_{time.strftime('%Y%m%d_%H%M%S')}.json").write_text(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
