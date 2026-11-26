"""Blueprint HTTP tipis: parsing request -> service -> serialisasi (kontrak §7)."""
from __future__ import annotations

from urllib.parse import quote

from flask import Blueprint, Response, current_app, jsonify, render_template, request

from . import sse
from .service import BadRequest, NotFound

bp = Blueprint("api", __name__)


def _ds():
    return current_app.extensions["ds"]


@bp.get("/")
def index():
    return render_template("index.html")


@bp.post("/api/v1/files")
def upload():
    f = request.files.get("file")
    if f is None:
        raise BadRequest("field 'file' tidak ada")
    data = f.read(_ds()["cfg"].max_upload_bytes + 2)
    return jsonify(_ds()["service"].upload(f.filename or "", data))


@bp.get("/api/v1/files/<file_id>")
def download(file_id: str):
    meta, data = _ds()["service"].download(file_id)
    name = meta["filename"]
    ascii_name = name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
    return Response(data, mimetype="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}",
        "X-Resolve-Source": meta["source"], "X-Resolve-Time-Ms": f"{meta['resolve_ms']:.2f}",
        "X-DHT-Hops": str(meta["hops"]), "X-Checksum-SHA256": meta["sha256"], "X-Served-By-Node": str(meta["node_id"])})


@bp.get("/api/v1/files")
def list_files():
    return jsonify(_ds()["service"].list_files())


@bp.post("/api/v1/jobs")
def submit_job():
    body = request.get_json(silent=True) or {}
    job = _ds()["jobs"].submit(str(body.get("type", "")))
    return jsonify({"job_id": job.job_id, "mode": job.mode}), 202


@bp.get("/api/v1/jobs/<job_id>")
def job_status(job_id: str):
    job = _ds()["jobs"].get(job_id)
    if job is None:
        raise NotFound("job tidak ditemukan")
    return jsonify(job.to_dict())


@bp.get("/api/v1/telemetry")
def telemetry():
    d = _ds()
    nodes = d["registry"].snapshot()
    cs = d["cache"].stats()
    return jsonify({"master": "up", "nodes": [{"id": n["id"], "port": n["port"], "up": n["up"]} for n in nodes],
                    "nodes_up": sum(1 for n in nodes if n["up"]), "cache": {"size": cs.size, "capacity": cs.capacity},
                    "coordinator": "up" if d["jobs"].coordinator_up else "down"})


@bp.get("/api/v1/metrics")
def metrics():
    d = _ds()
    return jsonify(d["metrics"].snapshot(d["cache"].stats(), d["rpc"].stats))


@bp.get("/api/v1/events")
def events():
    return Response(sse.stream(_ds()["events"]), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
