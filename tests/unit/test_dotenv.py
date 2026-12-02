import os

from distristore.common.config import Config, load_dotenv


def test_dotenv_loaded_env_wins_and_comments(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("﻿DS_HOST=10.1.2.3    # iklan\nDS_BIND_HOST=\nDS_GATEWAY_PORT=9090\nDS_NODES=1.1.1.1:8001,2.2.2.2:8001\n# DS_NODE_COUNT=99\n",
                 encoding="utf-8")
    for k in ("DS_HOST", "DS_BIND_HOST", "DS_GATEWAY_PORT", "DS_NODES", "DS_NODE_COUNT", "DS_NO_DOTENV"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DS_GATEWAY_PORT", "7070")  # environment menang atas .env
    load_dotenv(f)
    monkeypatch.setenv("DS_NO_DOTENV", "1")  # from_env jangan baca .env pengembang
    c = Config.from_env()
    assert c.host == "10.1.2.3" and c.bind == "10.1.2.3" and c.gateway_port == 7070
    assert c.node_addrs == [("1.1.1.1", 8001), ("2.2.2.2", 8001)] and c.node_count == 4
    for k in ("DS_HOST", "DS_NODES"):
        os.environ.pop(k, None)
