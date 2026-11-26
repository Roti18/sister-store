"""Storage: atomicity, crash recovery, path traversal, integritas."""
import hashlib
import threading

import pytest

from distristore.common.ids import file_id_for
from distristore.rpc.errors import IntegrityError, NotFound
from distristore.storage.store import BlobStore

pytestmark = pytest.mark.unit


def put(s, name, data: bytes):
    fid = file_id_for(name)
    return fid, s.put(fid, int(fid, 16) % 65536, name, hashlib.sha256(data).hexdigest(), data)


def test_put_get_identical(tmp_path):
    s = BlobStore(tmp_path)
    fid, _ = put(s, "a.txt", b"isi")
    meta, data = s.get(fid)
    assert data == b"isi" and meta["filename"] == "a.txt" and s.exists(fid) and len(s.list()) == 1


def test_integrity_error_leaves_nothing(tmp_path):
    s = BlobStore(tmp_path)
    fid = file_id_for("x")
    with pytest.raises(IntegrityError):
        s.put(fid, 1, "x", "0" * 64, b"data")
    assert not list(s.blobs.iterdir()) and not list(s.tmp.iterdir()) and not s.list()


def test_not_found(tmp_path):
    with pytest.raises(NotFound):
        BlobStore(tmp_path).get("a" * 40)


def test_crash_between_blob_and_meta_recovers(tmp_path):
    s = BlobStore(tmp_path)
    fid, _ = put(s, "ok.txt", b"ok")
    orphan = "b" * 40
    (s.blobs / f"{orphan}.bin").write_bytes(b"setengah jadi")
    (s.tmp / "sisa.part").write_bytes(b"x")
    s2 = BlobStore(tmp_path)
    assert s2.recover() == 1
    assert not (s2.blobs / f"{orphan}.bin").exists() and not list(s2.tmp.iterdir())
    assert [m["file_id"] for m in s2.list()] == [fid]


def test_concurrent_same_name_not_mixed(tmp_path):
    s = BlobStore(tmp_path)
    versions = [bytes([i]) * 50_000 for i in range(8)]
    ts = [threading.Thread(target=put, args=(s, "same.bin", v)) for v in versions]
    [t.start() for t in ts]
    [t.join() for t in ts]
    _, data = s.get(file_id_for("same.bin"))
    assert data in versions


@pytest.mark.parametrize("name", ["../../etc/passwd", "a/b\\c", "日本語.txt", "x" * 300, "con.txt", "a:b*c?.txt"])
def test_malicious_names_never_become_paths(tmp_path, name):
    s = BlobStore(tmp_path)
    fid, _ = put(s, name, b"d")
    names = {p.name for d in (s.blobs, s.meta) for p in d.iterdir()}
    assert names == {f"{fid}.bin", f"{fid}.json"}
    assert s.get(fid)[0]["filename"] == name


def test_bitrot_detected(tmp_path):
    s = BlobStore(tmp_path)
    fid, _ = put(s, "r.txt", b"abcdef")
    (s.blobs / f"{fid}.bin").write_bytes(b"abcdeX")
    with pytest.raises(IntegrityError):
        s.get(fid)


def test_bad_file_id_rejected(tmp_path):
    with pytest.raises(ValueError):
        BlobStore(tmp_path).get("../etc")
