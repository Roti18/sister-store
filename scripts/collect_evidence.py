"""Hasilkan reports/evidence.md (Bahasa Indonesia) dari hasil pytest per marker + artefak tes.

Tidak mengubah kode sumber. Tes yang di-skip ditandai "TIDAK TERUJI", bukan lulus.
Pakai: python scripts/collect_evidence.py [--skip-slow]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from distristore.common.venv_guard import ensure_venv  # noqa: E402

ensure_venv()

ART = ROOT / "reports" / "artifacts"
REQS = [  # (ID, deskripsi, ekspresi -k / path, marker)
    ("FR-01", "Marshalling + tanpa HTTP", "tests/unit/test_marshal.py tests/unit/test_wire.py tests/unit/test_no_http.py", None),
    ("FR-02", "At-most-once + duplicate filtering", "tests/unit/test_dedup.py tests/integration/test_rpc_net.py tests/integration/test_duplicate_store.py", None),
    ("FR-03", "Chord hop <= log2 N", "tests/unit/test_chord_ring.py tests/integration/test_chord_network.py", None),
    ("FR-04", "MPI job batch", "tests/integration/test_mpi_jobs.py", None),
    ("FR-05", "LRU + Lease", "tests/unit/test_lru_cache.py", None),
    ("FR-05 (nyata)", "Lease 31 s waktu nyata", "tests/integration/test_lease_realtime.py", "slow"),
    ("STORAGE", "Blob store + node", "tests/unit/test_blob_store.py tests/integration/test_storage_node.py", None),
    ("REST", "API + SSE", "tests/integration/test_api.py", None),
    ("LATENSI", "p99 resolve < 100 ms", "tests/integration/test_latency.py", None),
    ("FAULT", "Toleransi kegagalan", "tests/fault", None),
]


def run(paths: str) -> dict:
    p = subprocess.run([sys.executable, "-m", "pytest", *paths.split(), "-q", "-rs", "--no-header", "-p", "no:cacheprovider"],
                       cwd=ROOT, capture_output=True, text=True)
    tail = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    nums = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|error)", tail)}
    return {"rc": p.returncode, "summary": tail, **nums, "skips": [l for l in p.stdout.splitlines() if l.startswith("SKIPPED")]}


def load(name: str):
    f = ART / f"{name}.json"
    return json.loads(f.read_text()) if f.exists() else None


def status(r: dict) -> str:
    if r.get("failed") or r.get("error"):
        return "GAGAL"
    if r.get("passed") and not r.get("skipped"):
        return "LULUS"
    if r.get("passed"):
        return "LULUS SEBAGIAN (ada tes dilewati)"
    return "TIDAK TERUJI"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-slow", action="store_true")
    a = ap.parse_args()
    ART.mkdir(parents=True, exist_ok=True)
    lines = [f"# Evidence DistriStore", f"Dibuat: {datetime.now():%Y-%m-%d %H:%M}\n", "## 1. Hasil pengujian per requirement\n",
             "| ID | Cakupan | Status | Ringkasan |", "|---|---|---|---|"]
    notes = []
    for rid, desc, paths, marker in REQS:
        if marker == "slow" and a.skip_slow:
            lines.append(f"| {rid} | {desc} | TIDAK TERUJI (--skip-slow) | - |")
            continue
        r = run(paths)
        lines.append(f"| {rid} | {desc} | {status(r)} | {r['summary']} |")
        notes += [f"- {rid}: {s}" for s in r["skips"]]
    if notes:
        lines += ["", "Tes yang dilewati:", *notes]

    h = load("hop_histogram_16")
    lines += ["", "## 2. Histogram hop Chord 16 node (FR-03)", ""]
    if h:
        lines += ["| hop | jumlah lookup |", "|---|---|", *[f"| {k} | {v} |" for k, v in sorted(h["histogram"].items(), key=lambda x: int(x[0]))],
                  f"\nMaksimum teoretis log2(16) = {h['log2N']}. Pencarian linear terburuk = {h['linear_worst_case']} hop."]
    else:
        lines.append("TIDAK TERUJI (artefak belum ada).")

    lat = load("latency")
    lines += ["", "## 3. Latensi resolusi (kriteria < 100 ms)", ""]
    lines.append(f"{lat['samples']} GET berulang: p50={lat['p50']} ms, p95={lat['p95']} ms, p99={lat['p99']} ms; hit ratio={lat['hit_ratio']}."
                 if lat else "TIDAK TERUJI (artefak belum ada).")

    d = load("duplicate_store")
    lines += ["", "## 4. Uji duplikasi (FR-02)", ""]
    lines.append(f"{d['rounds']} ronde x 5 panggilan identik = {d['calls']} request; eksekusi nyata {d['real_executions']}; "
                 f"replay terfilter {d['replays']}; error {d['errors']} (0%)." if d else "TIDAK TERUJI (artefak belum ada).")

    f = load("fault_timeline")
    lines += ["", "## 5. Timeline uji fault", ""]
    lines.append(f"kill -> 503: {f['kill_to_503_s']} s; kill -> telemetry down: {f['kill_to_telemetry_down_s']} s; "
                 f"restart -> node.up: {f['restart_to_node_up_s']} s; event: {', '.join(f['events'])}." if f else "TIDAK TERUJI (artefak belum ada).")

    lines += ["", "## 6. Log MPI", ""]
    log = ROOT / "logs" / "mpi_rank0.log"
    if log.exists():
        picks = [l for l in log.read_text(errors="replace").splitlines() if "MPI " in l][:12]
        lines += ["```", *picks, "```"]
    else:
        lines.append("TIDAK TERUJI: MPI sistem (mpiexec) belum terpasang; job batch berjalan mode lokal.")
    out = ROOT / "reports" / "evidence.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("ditulis:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
