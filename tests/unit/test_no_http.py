"""FR-01: tidak ada import HTTP di rpc/chord/storage/mpi; service.py tanpa Flask & HTTP client."""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.unit


def test_check_no_http_script():
    assert subprocess.run([sys.executable, str(ROOT / "scripts" / "check_no_http.py")]).returncode == 0


def _imports(path: Path) -> set[str]:
    out = set()
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
            out.add(n.module.split(".")[0])
    return out


@pytest.mark.parametrize("f", ["service.py", "node_registry.py", "jobs.py", "coordinator_client.py"])
def test_master_internal_no_flask_or_http(f):
    assert not (_imports(ROOT / "distristore" / "master" / f) & {"flask", "requests", "urllib", "http", "aiohttp"})


def test_no_sql_or_pickle_anywhere():
    for p in (ROOT / "distristore").rglob("*.py"):
        assert not (_imports(p) & {"sqlite3", "pickle", "sqlalchemy", "shelve"}), p
