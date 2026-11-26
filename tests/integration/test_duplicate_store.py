"""FR-02 / kriteria 3 pada STORE_FILE nyata: 5 thread seq identik x 20 ronde, error overwrite = 0."""
import hashlib
import json
import threading

import pytest

from conftest import Cluster, write_artifact
from distristore.common.ids import file_id_for, key_for
from distristore.rpc import methods as M
from distristore.rpc.client import RpcClient

pytestmark = pytest.mark.integration


def test_duplicate_store_zero_errors(tmp_path):
    c = Cluster(tmp_path, 1, with_master=False).start()
    try:
        cli = RpcClient(c.cfg)
        port, errors, ok = c.base, [], 0
        fid = file_id_for("dup.bin")
        key = key_for(fid, c.cfg.m_bits)
        total_calls = replays = 0
        for rnd in range(20):
            data = bytes([rnd]) * 2048
            sha = hashlib.sha256(data).hexdigest()
            res = []

            def call(payload=data, s=sha):
                try:
                    res.append(cli.call("127.0.0.1", port, M.STORE_FILE, fid, key, "dup.bin", s, payload, seq=5000 + rnd))
                except Exception as e:  # noqa: BLE001
                    errors.append(e)

            ts = [threading.Thread(target=call) for _ in range(5)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            total_calls += 5
            ok += len(res)
            meta, blob = (None, None)
            m = json.loads((tmp_path / "data" / f"node_{port}" / "meta" / f"{fid}.json").read_text())
            assert m["seq"] == 5000 + rnd
        replays = cli.stats["duplicates_filtered"]
        # seq sama, payload BERBEDA: harus replay, tidak menimpa
        other = b"BEDA" * 100
        r = cli.call("127.0.0.1", port, M.STORE_FILE, fid, key, "dup.bin", hashlib.sha256(other).hexdigest(), other, seq=5019)
        meta = json.loads((tmp_path / "data" / f"node_{port}" / "meta" / f"{fid}.json").read_text())
        assert meta["size"] == 2048 and meta["seq"] == 5019
        assert not errors and ok == 100 and replays >= 80
        write_artifact("duplicate_store", {"rounds": 20, "calls": total_calls, "real_executions": 20,
                                           "replays": cli.stats["duplicates_filtered"], "errors": len(errors)})
    finally:
        c.stop()
