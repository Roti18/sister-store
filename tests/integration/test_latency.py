"""Kriteria latensi < 100 ms: 200 GET berulang, p99 X-Resolve-Time-Ms, hit ratio >= 0.9."""
import pytest
import requests

from conftest import write_artifact

pytestmark = pytest.mark.integration


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p / 100 * len(v)))]


def test_cached_resolve_p99_under_100ms(cluster):
    fid = cluster.upload("latensi.bin", b"l" * 4096).json()["file_id"]
    cold = hit = []
    first = cluster.get(fid)  # warm-up
    ms, src = [], []
    for _ in range(200):
        r = cluster.get(fid)
        ms.append(float(r.headers["X-Resolve-Time-Ms"]))
        src.append(r.headers["X-Resolve-Source"])
    m = requests.get(cluster.base_url + "/api/v1/metrics").json()
    write_artifact("latency", {"samples": 200, "p50": pct(ms, 50), "p95": pct(ms, 95), "p99": pct(ms, 99),
                               "source_hits": src.count("cache-hit"), "hit_ratio": m["cache"]["hit_ratio"],
                               "first_source": first.headers["X-Resolve-Source"]})
    assert pct(ms, 99) < 100
    assert m["cache"]["hit_ratio"] >= 0.9
