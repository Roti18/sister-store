"""create_app(): merakit EventBus, Metrics, RpcClient, NodeRegistry, LRUCache, FileService, JobManager."""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from ..common.config import Config
from ..common.events import EventBus
from ..rpc.client import RpcClient
from .api import bp
from .jobs import JobManager
from .lru_cache import LRUCache
from .metrics import Metrics
from .node_registry import NodeRegistry
from .service import FileService, ServiceError, ServiceUnavailable

log = logging.getLogger("master")
WEB = Path(__file__).resolve().parents[1] / "web"


def _err(code: str, detail: str, status: int, node=None):
    return jsonify({"error": code, "detail": detail, "node": node}), status


def create_app(cfg: Config | None = None, start_threads: bool = True) -> Flask:
    cfg = cfg or Config.from_env()
    app = Flask(__name__, template_folder=str(WEB / "templates"), static_folder=str(WEB / "static"),
                static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = cfg.max_upload_bytes + 1024 * 1024  # + overhead multipart; batas tepat di service
    events = EventBus()
    rpc = RpcClient(cfg, events=events)
    metrics = Metrics()
    registry = NodeRegistry(cfg, rpc, events)
    cache = LRUCache(cfg.lru_capacity, cfg.lease_ttl_s, events=events)
    service = FileService(cfg, rpc, registry, cache, metrics, events)
    jobs = JobManager(cfg, service, rpc, events)
    app.extensions["ds"] = {"cfg": cfg, "events": events, "rpc": rpc, "metrics": metrics, "registry": registry,
                            "cache": cache, "service": service, "jobs": jobs}
    app.register_blueprint(bp)

    @app.errorhandler(ServiceError)
    def _svc(e: ServiceError):
        return _err(e.code, str(e), e.http, getattr(e, "node", None))

    @app.errorhandler(HTTPException)
    def _http(e: HTTPException):
        code = {400: "bad_request", 404: "not_found", 413: "too_large"}.get(e.code, "bad_request" if e.code < 500 else "internal_error")
        return _err(code, e.description or e.name, e.code)

    @app.errorhandler(Exception)
    def _any(e: Exception):
        log.exception("error tak terduga")
        return _err("internal_error", "kesalahan internal", 500)

    if start_threads:
        registry.start()
        jobs.start()

        def sweeper():
            while True:
                threading.Event().wait(10)
                try:
                    cache.sweep_expired()
                except Exception:
                    log.exception("sweeper gagal")

        threading.Thread(target=sweeper, daemon=True, name="sweeper").start()
    return app
