"""JobManager: job batch lokal (thread) atau delegasi ke koordinator MPI (FR-04, RSK-03)."""
from __future__ import annotations

import collections
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field

from ..common.config import Config
from ..common.events import EventBus
from ..mpi import tasks
from ..rpc.client import RpcClient
from ..rpc.errors import RpcError
from .coordinator_client import CoordinatorClient
from .service import BadRequest, FileService, ServiceUnavailable

log = logging.getLogger("jobs")


class _Cancelled(Exception):
    pass


@dataclass
class Job:
    job_id: str
    type: str
    mode: str
    status: str = "queued"
    total: int = 0
    done: int = 0
    result: dict | None = None
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def to_dict(self) -> dict:
        return {"job_id": self.job_id, "type": self.type, "mode": self.mode, "status": self.status,
                "progress": (self.done / self.total) if self.total else (1.0 if self.status == "done" else 0.0),
                "result": self.result, "error": self.error}


class JobManager:
    def __init__(self, cfg: Config, service: FileService, rpc: RpcClient, events: EventBus):
        self.cfg, self.service, self.rpc, self.events = cfg, service, rpc, events
        self.coord = CoordinatorClient(cfg, rpc)
        self._jobs: collections.OrderedDict[str, Job] = collections.OrderedDict()
        self._lock = threading.Lock()
        self.coordinator_up = False
        self._stop = threading.Event()

    def _add(self, job: Job) -> None:
        with self._lock:
            self._jobs[job.job_id] = job
            while len(self._jobs) > 200:
                self._jobs.popitem(last=False)

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def cancel(self, job_id: str) -> Job | None:
        """Batalkan job. Lokal: berhenti di berkas berikutnya. MPI: hasil dibuang (job MPI yang sudah berjalan tak bisa dihentikan)."""
        job = self.get(job_id)
        if job is None:
            return None
        if job.status in ("queued", "running"):
            job.status, job.finished_at = "cancelled", time.time()
            self.events.emit("job.cancelled", f"job {job_id} dibatalkan", {"job_id": job_id})
        return job

    def submit(self, job_type: str) -> Job:
        if job_type not in tasks.JOB_TYPES:
            raise BadRequest(f"type harus salah satu dari {tasks.JOB_TYPES}")
        listing = self.service.list_files()
        files = [{"file_id": f["file_id"], "filename": f["filename"], "size": f["size"], "sha256": f["sha256"],
                  "node_id": f["node_id"], "host": f["host"], "port": f["port"]} for f in listing["files"]]
        job_id = uuid.uuid4().hex[:8]
        use_mpi = len(files) >= self.cfg.mpi_min_files and self.coord.ping()
        job = Job(job_id, job_type, "mpi" if use_mpi else "local", total=len(files))
        self._add(job)
        self.events.emit("job.submitted", f"job {job_id} {job_type} ({len(files)} berkas)", {"job_id": job_id})
        if use_mpi:
            try:
                self.coord.submit(job_id, job_type, files)
                job.status = "running"
                self.events.emit("job.dispatched_mpi", f"job {job_id} dikirim ke koordinator MPI", {"job_id": job_id})
                return job
            except RpcError:
                job.mode = "local"
                log.warning("koordinator gagal, job %s dijalankan lokal", job_id)
        self.events.emit("job.local", f"job {job_id} dijalankan lokal", {"job_id": job_id})
        threading.Thread(target=self._run_local, args=(job, files), daemon=True, name=f"job-{job_id}").start()
        return job

    def _run_local(self, job: Job, files: list[dict]) -> None:
        job.status = "running"

        def prog(done: int, total: int) -> None:
            if job.status == "cancelled":
                raise _Cancelled()
            job.done = done
            self.events.emit("job.progress", f"job {job.job_id} {done}/{total}", {"job_id": job.job_id})

        try:
            job.result = tasks.process_chunk(job.type, files, self.rpc, prog)
            if job.status == "cancelled":
                return
            job.done, job.status = job.total, "done"
            self.events.emit("job.done", f"job {job.job_id} selesai (lokal)", {"job_id": job.job_id})
        except _Cancelled:
            return
        except Exception as e:
            job.status, job.error = "failed", str(e)
            self.events.emit("job.failed", f"job {job.job_id} gagal: {e}", {"job_id": job.job_id})
        job.finished_at = time.time()

    # ---- thread latar: ping koordinator + poll status job mpi ----
    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="job-poller").start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        tick = 0
        while not self._stop.wait(0.5):
            tick += 1
            try:
                if tick % 6 == 1:
                    self.coordinator_up = self.coord.ping()
                with self._lock:
                    pending = [j for j in self._jobs.values() if j.mode == "mpi" and j.status in ("queued", "running")]
                for j in pending:
                    self._poll(j)
            except Exception:
                log.exception("job poller gagal")

    def _poll(self, j: Job) -> None:
        try:
            s = self.coord.status(j.job_id)
        except RpcError:
            return
        if j.status == "cancelled":
            return
        j.total = int(s.get("total", j.total) or j.total)
        j.done = int(s.get("done", j.done) or 0)
        st = s.get("status", j.status)
        if st != j.status or st == "running":
            self.events.emit("job.progress", f"job {j.job_id} {j.done}/{j.total}", {"job_id": j.job_id})
        j.status = st
        if st == "done":
            j.result, j.finished_at = s.get("result"), time.time()
            self.events.emit("job.done", f"job {j.job_id} selesai (mpi)", {"job_id": j.job_id})
        elif st == "failed":
            j.error, j.finished_at = s.get("error"), time.time()
            self.events.emit("job.failed", f"job {j.job_id} gagal: {j.error}", {"job_id": j.job_id})
