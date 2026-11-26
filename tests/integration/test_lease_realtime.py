"""FR-05 waktu nyata (TTL 30 s asli): diam 31 s -> network-lookup + event cache.lease_expired."""
import time

import pytest

from conftest import wait_until, write_artifact

pytestmark = [pytest.mark.integration, pytest.mark.slow]


def test_lease_expires_after_31s(cluster):
    fid = cluster.upload("lease.txt", b"lease").json()["file_id"]
    assert cluster.get(fid).headers["X-Resolve-Source"] == "cache-hit"
    sse = cluster.sse()
    try:
        wait_until(lambda: sse._r is not None, 5)
        time.sleep(31)
        r = cluster.get(fid)
        assert r.status_code == 200 and r.headers["X-Resolve-Source"] == "network-lookup"
        wait_until(lambda: "cache.lease_expired" in sse.types(), 3, 0.1, msg="event lease_expired")
        write_artifact("lease_realtime", {"idle_s": 31, "source_after": r.headers["X-Resolve-Source"]})
    finally:
        sse.close()
