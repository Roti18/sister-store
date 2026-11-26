"""Storage node (subprocess nyata): store/retrieve/list, integritas, key salah, kill -9 + restart, ring 4 node."""
import hashlib
import threading
import time

import pytest

from conftest import Cluster, wait_until
from distristore.common.ids import file_id_for, key_for
from distristore.rpc import methods as M
from distristore.rpc.client import RpcClient
from distristore.rpc.errors import RpcRemoteError

pytestmark = pytest.mark.integration


def args_for(c, name, data, key=None):
    fid = file_id_for(name)
    return fid, (fid, key_for(fid, c.cfg.m_bits) if key is None else key, name, hashlib.sha256(data).hexdigest(), data)


def test_single_node_store_retrieve_list(tmp_path):
    c = Cluster(tmp_path, 1, with_master=False).start()
    try:
        cli, p = RpcClient(c.cfg), c.base
        fid, a = args_for(c, "doc.txt", b"halo node")
        assert cli.call("127.0.0.1", p, M.STORE_FILE, *a)["stored"]
        r = cli.call("127.0.0.1", p, M.RETRIEVE_FILE, fid)
        assert r["payload"] == b"halo node" and r["filename"] == "doc.txt"
        assert [f["file_id"] for f in cli.call("127.0.0.1", p, M.LIST_FILES)] == [fid]

        # sha256 salah -> INTEGRITY_ERROR, tidak ada sisa
        fid2 = file_id_for("bad.txt")
        with pytest.raises(RpcRemoteError) as e:
            cli.call("127.0.0.1", p, M.STORE_FILE, fid2, key_for(fid2, 16), "bad.txt", "0" * 64, b"x")
        assert e.value.status == M.Status.INTEGRITY_ERROR
        assert not (tmp_path / "data" / f"node_{p}" / "blobs" / f"{fid2}.bin").exists()
        # key tidak cocok -> BAD_REQUEST
        _, a = args_for(c, "k.txt", b"x", key=1)
        with pytest.raises(RpcRemoteError) as e:
            cli.call("127.0.0.1", p, M.STORE_FILE, *a)
        assert e.value.status == M.Status.BAD_REQUEST
        with pytest.raises(RpcRemoteError) as e:
            cli.call("127.0.0.1", p, M.RETRIEVE_FILE, "f" * 40)
        assert e.value.status == M.Status.NOT_FOUND
    finally:
        c.stop()


def test_kill9_restart_keeps_data_and_replay(tmp_path):
    c = Cluster(tmp_path, 1, with_master=False).start()
    try:
        cli, p = RpcClient(c.cfg), c.base
        fid, a = args_for(c, "persist.txt", b"awet")
        cli.call("127.0.0.1", p, M.STORE_FILE, *a, seq=31)
        c.kill_node(0)
        c.start_node(0)
        assert cli.call("127.0.0.1", p, M.RETRIEVE_FILE, fid)["payload"] == b"awet"
        before = cli.stats["duplicates_filtered"]
        cli.call("127.0.0.1", p, M.STORE_FILE, *a, seq=31)  # seq lama -> REPLAYED
        assert cli.stats["duplicates_filtered"] == before + 1
    finally:
        c.stop()


def test_ring_4_nodes_consistent_find_successor(tmp_path):
    c = Cluster(tmp_path, 4, with_master=False).start()
    try:
        cli = RpcClient(c.cfg)
        keys = [0, 100, 20000, 40000, 65535]

        def consistent():
            for k in keys:
                owners = {cli.call("127.0.0.1", port, M.FIND_SUCCESSOR, k, [])["node_id"] for port in c.ports}
                if len(owners) != 1:
                    return False
            return True

        wait_until(consistent, 15, 0.5, msg="FIND_SUCCESSOR konsisten")
    finally:
        c.stop()


def test_parallel_identical_store_written_once(tmp_path):
    c = Cluster(tmp_path, 1, with_master=False).start()
    try:
        cli, p = RpcClient(c.cfg), c.base
        fid, a = args_for(c, "once.bin", b"z" * 4096)
        ts = [threading.Thread(target=cli.call, args=("127.0.0.1", p, M.STORE_FILE, *a), kwargs={"seq": 1}) for _ in range(5)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        blob = tmp_path / "data" / f"node_{p}" / "blobs" / f"{fid}.bin"
        m1 = blob.stat().st_mtime_ns
        time.sleep(0.05)
        cli.call("127.0.0.1", p, M.STORE_FILE, *a, seq=1)
        assert blob.stat().st_mtime_ns == m1
    finally:
        c.stop()
