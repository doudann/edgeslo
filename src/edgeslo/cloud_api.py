"""Service Cloud : ingestion des lots Edge, stockage, dashboard public, métriques.

  POST /ingest          lots signés par les nœuds Edge (HMAC + anti-rejeu)
  GET  /                dashboard web public (rafraîchi toutes les 500 ms)
  GET  /api/stats       chiffres clés pour le dashboard
  GET  /api/recent      derniers événements
  GET  /api/export.csv  tous les événements horodatés (X-Admin-Token) -> outil SLO
  POST /admin/fault     {"slow_ms":..,"error_rate":..} dégradation volontaire (X-Admin-Token)
  GET  /metrics, /health

Un événement "apparaît dans le dashboard" dès qu'il est validé en base
(t_stored) : c'est la source de données lue par la page.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import random
import sqlite3
import threading
import zlib
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from .common import env, now, parse_node_secrets, setup_logging, verify

log = setup_logging("cloud")

DB_PATH = env("CLOUD_DB", "data/cloud/events.db")
NODE_SECRETS = parse_node_secrets(env("NODE_SECRETS", "edge-01:change-me"))
ADMIN_TOKEN = env("ADMIN_TOKEN", "admin-token")
MAX_BODY = int(env("MAX_BODY_BYTES", str(2 * 1024 * 1024)))  # 2 Mo par lot
MAX_EVENTS = 1000
# corps décompressé borné (protection contre les « bombes » gzip)
MAX_DECOMPRESSED = int(env("MAX_DECOMPRESSED_BYTES", str(8 * MAX_BODY)))

COLUMNS = ["event_id", "node_id", "sensor_id", "seq", "value", "zone", "alert",
           "t_gen", "t_pub", "t_edge_rx", "t_first_try", "t_edge_tx", "attempts",
           "blocked_cause", "t_blocked", "t_edge_down", "t_cloud_rx", "t_stored"]

M_ING = Counter("cloud_ingested_total", "Événements stockés")
M_DUP = Counter("cloud_duplicates_total", "Doublons ignorés (idempotence)")
M_AUTH = Counter("cloud_auth_failures_total", "Lots refusés (signature/identité)")
M_RXBYTES = Counter("cloud_ingest_bytes_total", "Octets des lots reçus : wire (sur le WAN) / raw (décompressés)",
                    ["stage"])
M_E2E = Histogram("cloud_e2e_latency_seconds", "Latence capteur -> stockage",
                  buckets=(.05, .1, .2, .3, .5, .75, 1, 1.5, 2, 3, 5, 10, 30, 60))
M_SEG = Histogram("cloud_segment_seconds", "Latence par segment", ["segment"],
                  buckets=(.001, .005, .01, .025, .05, .1, .25, .5, 1, 2, 5, 10, 30))

fault = {"slow_ms": 0.0, "error_rate": 0.0}

Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA synchronous=NORMAL")
db.execute(f"""CREATE TABLE IF NOT EXISTS events(
    event_id TEXT PRIMARY KEY, node_id TEXT, sensor_id TEXT, seq INTEGER, value REAL,
    zone TEXT, alert INTEGER, t_gen REAL, t_pub REAL, t_edge_rx REAL, t_first_try REAL,
    t_edge_tx REAL, attempts INTEGER, blocked_cause TEXT, t_blocked REAL, t_edge_down REAL, t_cloud_rx REAL, t_stored REAL)""")
db.execute("CREATE INDEX IF NOT EXISTS idx_stored ON events(t_stored)")
db_lock = threading.Lock()

app = FastAPI(title="EdgeSLO Cloud")
DASHBOARD = (Path(__file__).parent / "static" / "dashboard.html").read_text(encoding="utf-8")


def _store(node_id: str, events: list[dict], t_rx: float) -> tuple[int, int]:
    rows = []
    for e in events:
        rows.append((e["event_id"], node_id, e.get("sensor_id"), e.get("seq"), e.get("value"),
                     e.get("zone"), int(bool(e.get("alert"))), e.get("t_gen"), e.get("t_pub"),
                     e.get("t_edge_rx"), e.get("t_first_try"), e.get("t_edge_tx"),
                     e.get("attempts"), e.get("blocked_cause"), e.get("t_blocked"), e.get("t_edge_down"), t_rx))
    with db_lock:
        db.execute("BEGIN")
        before = db.total_changes
        db.executemany(
            "INSERT OR IGNORE INTO events(event_id,node_id,sensor_id,seq,value,zone,alert,"
            "t_gen,t_pub,t_edge_rx,t_first_try,t_edge_tx,attempts,blocked_cause,t_blocked,"
            "t_edge_down,t_cloud_rx) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        inserted = db.total_changes - before
        t_stored = now()
        db.execute("UPDATE events SET t_stored=? WHERE t_stored IS NULL", (t_stored,))
        db.execute("COMMIT")
    for e in events:
        if e.get("t_gen"):
            M_E2E.observe(t_stored - e["t_gen"])
        if e.get("t_edge_rx") and e.get("t_edge_tx"):
            M_SEG.labels("edge").observe(
                max(e["t_edge_tx"] - e["t_edge_rx"] - (e.get("t_blocked") or 0), 0))
        if e.get("t_edge_tx"):
            M_SEG.labels("wan").observe(max(t_rx - e["t_edge_tx"], 0))
    M_SEG.labels("cloud").observe(t_stored - t_rx)
    return inserted, len(rows) - inserted


def _gunzip_bounded(data: bytes) -> bytes:
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = d.decompress(data, MAX_DECOMPRESSED + 1)
    if len(out) > MAX_DECOMPRESSED or d.unconsumed_tail:
        raise HTTPException(status_code=413, detail="lot décompressé trop gros")
    if not d.eof:
        raise HTTPException(status_code=400, detail="gzip tronqué")
    return out


@app.post("/ingest")
async def ingest(request: Request,
                 x_node_id: str = Header(...), x_timestamp: str = Header(...),
                 x_signature: str = Header(...)):
    t_rx = now()
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(status_code=413, detail="lot trop gros")
    secret = NODE_SECRETS.get(x_node_id)
    if secret is None or not verify(secret, x_timestamp, body, x_signature):
        M_AUTH.inc()
        raise HTTPException(status_code=401, detail="signature invalide")
    if fault["slow_ms"]:
        await asyncio.sleep(fault["slow_ms"] / 1000.0)
    if fault["error_rate"] and random.random() < fault["error_rate"]:
        raise HTTPException(status_code=503, detail="panne injectée")
    raw = body
    if request.headers.get("content-encoding", "").lower() == "gzip":
        try:
            raw = _gunzip_bounded(body)
        except zlib.error:
            raise HTTPException(status_code=400, detail="gzip invalide") from None
    M_RXBYTES.labels("wire").inc(len(body))
    M_RXBYTES.labels("raw").inc(len(raw))
    try:
        payload = json.loads(raw)
        events = payload["events"]
        if (not isinstance(events, list) or len(events) > MAX_EVENTS
                or not all(isinstance(e, dict) and isinstance(e.get("event_id"), str)
                           for e in events)):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="lot mal formé") from None
    if payload.get("node_id") != x_node_id:
        M_AUTH.inc()
        raise HTTPException(status_code=401, detail="node_id incohérent")
    inserted, dups = await asyncio.to_thread(_store, x_node_id, events, t_rx)
    M_ING.inc(inserted)
    M_DUP.inc(dups)
    return {"accepted": inserted, "duplicates": dups}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return DASHBOARD


@app.get("/api/stats")
def stats():
    t = now()
    with db_lock:
        total = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        alerts = db.execute("SELECT COUNT(*) FROM events WHERE alert=1").fetchone()[0]
        lat = [r[0] for r in db.execute(
            "SELECT t_stored - t_gen FROM events WHERE t_stored > ?", (t - 60,))]
        last10 = db.execute("SELECT COUNT(*) FROM events WHERE t_stored > ?",
                            (t - 10,)).fetchone()[0]
        nodes = db.execute("SELECT COUNT(DISTINCT sensor_id) FROM events WHERE t_stored > ?",
                           (t - 60,)).fetchone()[0]
    lat.sort()

    def pct(q):
        return round(lat[min(len(lat) - 1, int(q * len(lat)))], 3) if lat else None
    return {"total": total, "alerts": alerts, "rate_per_s": round(last10 / 10, 1),
            "sensors_active": nodes, "p50_s": pct(.5), "p95_s": pct(.95),
            "p99_s": pct(.99), "now": t}


@app.get("/api/recent")
def recent(limit: int = 30):
    with db_lock:
        rows = db.execute(
            "SELECT sensor_id, value, zone, alert, t_gen, t_stored FROM events "
            "ORDER BY t_stored DESC, t_gen DESC LIMIT ?", (min(limit, 200),)).fetchall()
    return [{"sensor_id": r[0], "value": r[1], "zone": r[2], "alert": bool(r[3]),
             "latency_s": round(r[5] - r[4], 3), "t_stored": r[5]} for r in rows]


@app.get("/api/export.csv")
def export(x_admin_token: str = Header("")):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    with db_lock:
        for row in db.execute(f"SELECT {','.join(COLUMNS)} FROM events ORDER BY t_gen"):
            w.writerow(row)
    return PlainTextResponse(buf.getvalue(), media_type="text/csv")


@app.post("/admin/fault")
async def set_fault(request: Request, x_admin_token: str = Header("")):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403)
    fault.update({k: float(v) for k, v in (await request.json()).items() if k in fault})
    log.warning("dégradation Cloud : %s", fault)
    return fault


@app.post("/admin/reset")
def reset(x_admin_token: str = Header("")):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403)
    with db_lock:
        db.execute("DELETE FROM events")
    return {"ok": True}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/health")
def health():
    return JSONResponse({"status": "ok", "nodes": sorted(NODE_SECRETS)})


def main():
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("CLOUD_PORT", 8000)),
                log_level="warning")


if __name__ == "__main__":
    main()
