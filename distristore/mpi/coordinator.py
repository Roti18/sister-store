"""Koordinator MPI (rank 0): jembatan RPC <-> MPI. Hanya thread utama (executor) memanggil API MPI (FR-04)."""
from __future__ import annotations

import logging
import queue
import signal
import threading
import time

from mpi4py import MPI

from ..common.config import Config
from ..rpc import methods as M
from ..rpc.dedup import DedupTable
from ..rpc.errors import NotFound
from ..rpc.server import RpcServer
from . import tasks

log = logging.getLogger("mpi.coordinator")
TAG_JOB, TAG_PROGRESS = 1, 2


class Coordinator:
    def __init__(self, cfg: Config, comm):
        self.cfg, self.comm = cfg, comm
        self.size = comm.Get_size()
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.q: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        dedup = DedupTable(cfg.dedup_max_entries, cfg.dedup_ttl_s)
        self.server = RpcServer(cfg.bind, cfg.coord_port, {
            M.PING.id: lambda: {"node_id": 0}, M.JOB_SUBMIT.id: self.h_submit, M.JOB_STATUS.id: self.h_status}, cfg, dedup)
        self._progress_req = None

    # ---- handler RPC (thread RPC: hanya menyentuh queue/dict) ----
    def h_submit(self, job_id, job_type, files):
        if job_type not in tasks.JOB_TYPES:
            raise ValueError("job type tidak dikenal")
        with self.lock:
            self.jobs[job_id] = {"job_id": job_id, "status": "queued", "total": len(files), "done": 0,
                                 "progress": 0.0, "result": None, "error": None}
            self.q.put((job_id, job_type, files))
        return {"accepted": True}

    def h_status(self, job_id):
        with self.lock:
            j = self.jobs.get(job_id)
            if j is None:
                raise NotFound(job_id)
            return dict(j)

    def _set(self, job_id: str, **kw) -> None:
        with self.lock:
            self.jobs[job_id].update(kw)

    # ---- executor (thread utama) ----
    def run(self) -> None:
        self.server.start()
        for s in (signal.SIGINT, signal.SIGTERM):
            signal.signal(s, lambda *_: self.stop.set())
        log.info("koordinator siap: RPC :%d, workers=%d", self.cfg.coord_port, self.size - 1)
        while not self.stop.is_set():
            try:
                job = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            self._execute(*job)
        for r in range(1, self.size):
            log.info("MPI Isend -> rank %d tag=JOB STOP", r)
            self.comm.isend(("STOP",), dest=r, tag=TAG_JOB).wait()
        self.server.stop()

    def _execute(self, job_id: str, job_type: str, files: list[dict]) -> None:
        W = self.size - 1
        try:
            self._set(job_id, status="running")
            chunks = [[] for _ in range(W)]
            for i, f in enumerate(files):
                chunks[i % W].append(f)
            sizes = [len(c) for c in chunks]
            reqs = []
            for r in range(1, self.size):
                log.info("MPI Isend -> rank %d tag=JOB job=%s", r, job_id)
                reqs.append(self.comm.isend(("JOB", job_id, job_type), dest=r, tag=TAG_JOB))
            MPI.Request.Waitall(reqs)
            log.info("MPI Bcast root=0 job=%s type=%s", job_id, job_type)
            self.comm.bcast({"job_id": job_id, "job_type": job_type, "total": len(files)}, root=0)
            log.info("MPI Scatter root=0 chunks=%s", sizes)
            self.comm.scatter([[]] + chunks, root=0)
            done = {r: 0 for r in range(1, self.size)}
            finished = {r: sizes[r - 1] == 0 for r in done}
            while not all(finished.values()):
                if self._progress_req is None:
                    log.info("MPI Irecv <- ANY tag=PROGRESS")
                    self._progress_req = self.comm.irecv(source=MPI.ANY_SOURCE, tag=TAG_PROGRESS)
                st = MPI.Status()
                ok, msg = self._progress_req.test(status=st)
                if not ok:
                    time.sleep(0.05)
                    continue
                self._progress_req = None
                src, (d, t) = st.Get_source(), msg
                done[src] = d
                finished[src] = d >= t
                self._set(job_id, done=sum(done.values()))
            log.info("MPI Gather root=0")
            parts = self.comm.gather(None, root=0)
            result = tasks.merge_results(job_type, parts[1:])
            reduced = self.comm.reduce(0, op=MPI.SUM, root=0)  # koordinator menyumbang 0; worker menyumbang jumlah berkasnya
            log.info("MPI Reduce root=0 SUM=%s (diharapkan %d)", reduced, len(files))
            result["mpi"] = {"ranks": self.size, "workers": W, "files_reduced": reduced, "chunks": sizes}
            self._set(job_id, status="done", done=len(files), progress=1.0, result=result)
        except Exception as e:
            log.exception("job %s gagal", job_id)
            self._set(job_id, status="failed", error=str(e))


def run() -> None:
    from ..common.logging_setup import setup
    cfg = Config.from_env()
    setup("mpi_rank0", cfg)
    Coordinator(cfg, MPI.COMM_WORLD).run()
