"""FR-02: DedupTable (begin/finish/wait, TTL, batas, journal replay)."""
import threading

import pytest

from distristore.rpc.dedup import DONE, INFLIGHT, NEW, DedupTable

pytestmark = pytest.mark.unit


def test_new_inflight_done():
    d = DedupTable()
    k = (b"c" * 16, 1)
    assert d.begin(k)[0] == NEW
    assert d.begin(k)[0] == INFLIGHT
    d.finish(k, 0, b"resp", 3)
    st, e = d.begin(k)
    assert st == DONE and e.body == b"resp"


def test_wait_unblocks_on_finish():
    d = DedupTable()
    k = (b"c" * 16, 1)
    d.begin(k)
    threading.Timer(0.1, lambda: d.finish(k, 0, b"x")).start()
    assert d.wait(k, 2).body == b"x"


def test_ttl_and_max(fake_clock):
    d = DedupTable(max_entries=3, ttl_s=10, clock=fake_clock)
    for i in range(5):
        d.begin((b"c" * 16, i))
        d.finish((b"c" * 16, i), 0, b"")
    assert d.size() <= 3
    fake_clock.advance(11)
    assert d.begin((b"c" * 16, 4))[0] == NEW  # kedaluwarsa -> dianggap baru


def test_journal_replay(tmp_path):
    p = tmp_path / "j" / "journal.jsonl"
    d = DedupTable(journal_path=p)
    k = (b"\x01" * 16, 7)
    d.begin(k)
    d.finish(k, 0, b"hasil", 3)
    d.close()
    d2 = DedupTable(journal_path=p)
    st, e = d2.begin(k)
    assert st == DONE and e.body == b"hasil" and e.method_id == 3
    d2.close()


def test_corrupt_journal_line_ignored(tmp_path):
    p = tmp_path / "journal.jsonl"
    p.write_text("bukan json\n")
    DedupTable(journal_path=p).close()
