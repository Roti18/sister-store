"""FR-03 jaringan: 8 node nyata, hasil lookup = StaticRing."""
import random

import pytest

from conftest import Cluster, wait_until
from distristore.chord.ring import StaticRing
from distristore.rpc import methods as M
from distristore.rpc.client import RpcClient

pytestmark = pytest.mark.integration


def test_network_matches_static_ring(tmp_path):
    c = Cluster(tmp_path, 8, id_mode="even", with_master=False).start()
    try:
        cli = RpcClient(c.cfg)
        ring = StaticRing([c.node_ids[i] for i in range(8)], 16)
        rnd = random.Random(3)
        keys = [rnd.randrange(65536) for _ in range(200)]

        def all_match():
            for k in keys:
                r = cli.call("127.0.0.1", c.base + rnd.randrange(8), M.FIND_SUCCESSOR, k, [])
                if r["node_id"] != ring.successor(k):
                    return False
            return True

        wait_until(all_match, 30, 1.0, msg="lookup jaringan == StaticRing")
        hops = [cli.call("127.0.0.1", c.base, M.FIND_SUCCESSOR, k, [])["hops"] for k in keys]
        assert max(hops) <= 3  # ceil(log2 8)
    finally:
        c.stop()
