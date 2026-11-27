"""FR-02 + RPC jaringan nyata: at-most-once, respons hilang, timeout, node mati, journal restart, throughput."""
import threading
import time

import pytest

from conftest import find_free_block
from distristore.common.config import Config
from distristore.rpc import methods as M
from distristore.rpc.client import RpcClient
from distristore.rpc.dedup import DedupTable
from distristore.rpc.errors import RpcConnectionError, RpcRemoteError, RpcTimeout
from distristore.rpc.server import FaultHooks, RpcServer

pytestmark = pytest.mark.integration


class Counter:
    def __init__(self, delay=0.0):
        self.n, self.delay, self.lock = 0, delay, threading.Lock()

    def __call__(self, *a):
        time.sleep(self.delay)
        with self.lock:
            self.n += 1
            return {"stored": True, "n": self.n}


def make(handler, cfg, dedup=None, hooks=None):
    port = find_free_block(1)
    srv = RpcServer("127.0.0.1", port, {M.STORE_FILE.id: handler, M.PING.id: lambda: {"node_id": 1},
                                        M.RETRIEVE_FILE.id: handler}, cfg, dedup, hooks)
    srv.start()
    return srv, port


@pytest.fixture
def cfg():
    return Config.from_env(rpc_timeout_s=0.5, rpc_retries=2, rpc_retry_backoff_s=0.05)


def test_five_identical_calls_execute_once(cfg):
    h = Counter(delay=0.3)
    srv, port = make(h, cfg, DedupTable())
    cli = RpcClient(cfg)
    res = []
    ts = [threading.Thread(target=lambda: res.append(cli.call("127.0.0.1", port, M.STORE_FILE, "x", seq=77))) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    srv.stop()
    assert h.n == 1 and len(res) == 5 and all(r == res[0] for r in res)
    assert cli.stats["duplicates_filtered"] == 4


def test_twenty_rounds_no_duplicate_execution(cfg):
    h = Counter()
    srv, port = make(h, cfg, DedupTable())
    cli = RpcClient(cfg)
    for rnd in range(20):
        ts = [threading.Thread(target=cli.call, args=("127.0.0.1", port, M.STORE_FILE, "x"), kwargs={"seq": 1000 + rnd})
              for _ in range(5)]
        [t.start() for t in ts]
        [t.join() for t in ts]
    srv.stop()
    assert h.n == 20


def test_lost_response_then_retry_executes_once(cfg):
    h = Counter()
    hooks = FaultHooks()
    srv, port = make(h, cfg, DedupTable(), hooks)
    cli = RpcClient(cfg)
    hooks.drop_response_once.add((cli.client_id, 5))
    r = cli.call("127.0.0.1", port, M.STORE_FILE, "x", seq=5)
    srv.stop()
    assert h.n == 1 and r["stored"] and cli.stats["retries"] >= 1 and cli.stats["duplicates_filtered"] == 1


def test_timeout_matches_retries(cfg):
    srv, port = make(Counter(delay=5), cfg)
    cli = RpcClient(cfg)
    t0 = time.perf_counter()
    with pytest.raises(RpcTimeout):
        cli.call("127.0.0.1", port, M.RETRIEVE_FILE, "x", timeout=0.4, retries=1)
    dt = time.perf_counter() - t0
    srv.stop()
    assert 0.8 - 0.5 <= dt <= 0.8 + 0.5


def test_dead_node_connection_error_fast(cfg):
    port = find_free_block(1)
    t0 = time.perf_counter()
    with pytest.raises((RpcConnectionError, RpcTimeout)):  # Windows bisa timeout, Linux refused
        RpcClient(cfg).call("127.0.0.1", port, M.PING)
    assert time.perf_counter() - t0 < 3


def test_unknown_method_and_remote_error(cfg):
    srv, port = make(Counter(), cfg)
    cli = RpcClient(cfg)
    with pytest.raises(RpcRemoteError) as e:
        cli.call("127.0.0.1", port, M.LIST_FILES)
    srv.stop()
    assert e.value.status == M.Status.UNKNOWN_METHOD


def test_replay_survives_server_restart(cfg, tmp_path):
    j = tmp_path / "journal.jsonl"
    h1 = Counter()
    srv, port = make(h1, cfg, DedupTable(journal_path=j))
    cli = RpcClient(cfg)
    cli.call("127.0.0.1", port, M.STORE_FILE, "x", seq=9)
    srv.stop()
    h2 = Counter()
    srv2 = RpcServer("127.0.0.1", port, {M.STORE_FILE.id: h2}, cfg, DedupTable(journal_path=j))
    srv2.start()
    cli.call("127.0.0.1", port, M.STORE_FILE, "x", seq=9)
    srv2.stop()
    assert h1.n == 1 and h2.n == 0 and cli.stats["duplicates_filtered"] == 1


def test_ping_throughput_500_per_sec(cfg):
    srv, port = make(Counter(), cfg)
    cli = RpcClient(cfg)
    N, T = 1000, 8

    def work():
        for _ in range(N // T):
            cli.call("127.0.0.1", port, M.PING)

    t0 = time.perf_counter()
    ts = [threading.Thread(target=work) for _ in range(T)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    rate = N / (time.perf_counter() - t0)
    srv.stop()
    assert rate >= 500, f"{rate:.0f} RPC/s"
