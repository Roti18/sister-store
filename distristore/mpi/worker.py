"""Worker MPI (rank >= 1): Irecv job -> scatter chunk -> proses (RPC RETRIEVE_FILE) -> isend progress -> gather."""
from __future__ import annotations

import logging
import time

from mpi4py import MPI

from ..common.config import Config
from ..rpc.client import RpcClient
from . import tasks

log = logging.getLogger("mpi.worker")
TAG_JOB, TAG_PROGRESS = 1, 2


def run() -> None:
    from ..common.logging_setup import setup
    comm = MPI.COMM_WORLD
    rank = comm.Get_rank()
    cfg = Config.from_env()
    setup(f"mpi_rank{rank}", cfg)
    rpc = RpcClient(cfg)
    while True:
        msg = comm.irecv(source=0, tag=TAG_JOB).wait()
        if msg[0] == "STOP":
            log.info("rank %d berhenti", rank)
            break
        _, job_id, job_type = msg
        params = comm.bcast(None, root=0)  # parameter job disiarkan ke semua rank
        chunk = comm.scatter(None, root=0)
        pending, last = [], [0.0]

        def progress(done: int, total: int) -> None:
            now = time.time()
            if done == total or done % 10 == 0 or now - last[0] > 0.5:
                last[0] = now
                pending.append(comm.isend((done, total), dest=0, tag=TAG_PROGRESS))

        if not chunk:
            pending.append(comm.isend((0, 0), dest=0, tag=TAG_PROGRESS))
            result = tasks.merge_results(job_type, [])
        else:
            result = tasks.process_chunk(job_type, chunk, rpc, progress)
        if pending:
            MPI.Request.Waitall(pending)
        comm.gather(result, root=0)
        comm.reduce(len(chunk), op=MPI.SUM, root=0)
        log.info("rank %d/%d selesai job %s (%d berkas, bcast total=%s)", rank, comm.Get_size(), job_id, len(chunk), params["total"])
