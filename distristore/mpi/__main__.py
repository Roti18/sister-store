"""Entry point MPI: mpiexec -n 4 <venv python> -m distristore.mpi"""
from __future__ import annotations

from ..common.venv_guard import ensure_venv

ensure_venv()

import sys  # noqa: E402

from mpi4py import MPI  # noqa: E402


def main() -> int:
    comm = MPI.COMM_WORLD
    if comm.Get_size() < 2:
        sys.stderr.write("[DistriStore] butuh >= 2 proses MPI: mpiexec -n 4 python -m distristore.mpi\n")
        return 2
    if comm.Get_rank() == 0:
        from . import coordinator
        coordinator.run()
    else:
        from . import worker
        worker.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
