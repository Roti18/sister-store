"""RSK-01: kill 1 dari 8 node -> ring pulih <= 10 s, lookup tetap berhasil, tanpa LOOP_DETECTED."""
import random
import time

import pytest

from conftest import Cluster, wait_until
from distristore.rpc import methods as M
from distristore.rpc.client import RpcClient
from distristore.rpc.errors import RpcError, RpcRemoteError

pytestmark = pytest.mark.fault


def test_ring_heals_after_kill(tmp_path):
    c = Cluster(tmp_path, 8, id_mode="even", with_master=False).start()
    try:
        cli = RpcClient(c.cfg)
        victim = 3
        dead_id = c.node_ids[victim]
        c.kill_node(victim)
        t0 = time.time()
        alive_ports = [c.base + i for i in range(8) if i != victim]
        rnd = random.Random(5)
        keys = [rnd.randrange(65536) for _ in range(100)]

        def healed() -> bool:
            if not c.ring_ok():
                return False
            for k in keys:
                try:
                    r = cli.call("127.0.0.1", rnd.choice(alive_ports), M.FIND_SUCCESSOR, k, [])
                except RpcRemoteError as e:
                    assert e.status != M.Status.LOOP_DETECTED
                    return False
                except RpcError:
                    return False
                if r["node_id"] == dead_id:
                    return False
            return True

        wait_until(healed, 10, 0.5, msg="ring pulih <= 10 s")
        assert time.time() - t0 <= 10
    finally:
        c.stop()


def test_loop_guard_raises_instead_of_hanging():
    """Finger rusak (saling menunjuk) -> LoopDetected, bukan hang. Node in-process tanpa jaringan."""
    from distristore.chord.finger_table import NodeRef
    from distristore.chord.node import ChordNode
    from distristore.common.config import Config
    from distristore.rpc.errors import LoopDetected

    cfg = Config.from_env(m_bits=16)
    a = ChordNode(cfg, NodeRef(10, "h", 1), None)
    path = list(range(40))  # sudah lebih panjang dari 2*m
    with pytest.raises(LoopDetected):
        a.find_successor(5000, path)
