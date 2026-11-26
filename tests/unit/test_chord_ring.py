"""FR-03: in_range, FingerTable, StaticRing (hop <= 4 untuk 16 node), perbandingan linear."""
import math
import random

import pytest

from conftest import write_artifact
from distristore.chord.finger_table import FingerTable, NodeRef
from distristore.chord.ring import StaticRing, in_range
from distristore.common.ids import even_node_id, node_id_for

pytestmark = pytest.mark.unit

CASES = [  # (x, a, b, inclusive_right, expected)
    (5, 1, 10, True, True), (1, 1, 10, True, False), (10, 1, 10, True, True), (10, 1, 10, False, False),
    (0, 10, 5, True, True), (11, 10, 5, True, True), (5, 10, 5, True, True), (5, 10, 5, False, False),
    (7, 10, 5, True, False), (10, 10, 5, True, False), (3, 5, 5, True, True), (5, 5, 5, True, True),
    (5, 5, 5, False, False), (6, 5, 5, False, True), (0, 0, 1, True, False), (1, 0, 1, True, True),
    (65535, 65000, 100, True, True), (50, 65000, 100, True, True), (500, 65000, 100, True, False),
    (100, 65000, 100, False, False), (65001, 65000, 100, False, True), (2, 1, 3, False, True),
]


@pytest.mark.parametrize("x,a,b,inc,exp", CASES)
def test_in_range(x, a, b, inc, exp):
    assert in_range(x, a, b, inc) is exp


def test_finger_start_and_closest():
    ft = FingerTable(16, 100)
    assert ft.start(1) == 101 and ft.start(3) == 104
    ft.entries[5] = NodeRef(200, "h", 1)
    ft.entries[9] = NodeRef(900, "h", 2)
    assert ft.closest_preceding(1000).node_id == 900
    assert ft.closest_preceding(500).node_id == 200
    assert ft.closest_preceding(150) is None


def test_static_ring_16_nodes_max_4_hops():
    m = 16
    ids = [even_node_id(i, 16, m) for i in range(16)]
    ring = StaticRing(ids, m)
    rnd = random.Random(42)
    keys = [rnd.randrange(2 ** m) for _ in range(5000)]
    for n in ids:
        keys += [n, (n - 1) % 2 ** m, (n + 1) % 2 ** m]
    hist: dict[int, int] = {}
    for start in ids:
        for k in keys:
            owner, path = ring.lookup(start, k)
            assert owner == ring.successor(k)
            hops = len(path) - 1
            hist[hops] = hist.get(hops, 0) + 1
            assert hops <= 4, (start, k, path)
    write_artifact("hop_histogram_16", {"histogram": hist, "linear_worst_case": 15, "log2N": 4})


@pytest.mark.parametrize("n", [1, 2, 3, 5, 8, 16, 32, 64])
def test_max_hops_even(n):
    m = 16
    ids = [even_node_id(i, n, m) for i in range(n)]
    ring = StaticRing(ids, m)
    rnd = random.Random(n)
    worst = max(len(ring.lookup(s, rnd.randrange(2 ** m))[1]) - 1 for s in ids for _ in range(200))
    assert worst <= max(math.ceil(math.log2(n)), 0)


@pytest.mark.parametrize("n", [8, 32, 64])
def test_avg_hops_hash_mode(n):
    m = 16
    ids = [node_id_for("127.0.0.1", 8001 + i, m) for i in range(n)]
    ring = StaticRing(ids, m)
    rnd = random.Random(7)
    hs = [len(ring.lookup(rnd.choice(sorted(set(ids))), rnd.randrange(2 ** m))[1]) - 1 for _ in range(1000)]
    assert sum(hs) / len(hs) <= math.log2(n)  # dilaporkan; ambang longgar sesuai spec


def test_single_node_ring():
    ring = StaticRing([5], 16)
    assert ring.lookup(5, 1234) == (5, [5])
