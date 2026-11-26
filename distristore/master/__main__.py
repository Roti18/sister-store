"""Entry point Master: python -m distristore.master"""
from __future__ import annotations

from ..common.venv_guard import ensure_venv

ensure_venv()

from ..common.config import Config  # noqa: E402
from ..common.logging_setup import setup  # noqa: E402
from .app import create_app  # noqa: E402


def main() -> None:
    cfg = Config.from_env()
    setup("master", cfg)
    app = create_app(cfg)
    app.run(host=cfg.host, port=cfg.gateway_port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
