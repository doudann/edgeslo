"""Passerelle Edge : MQTT -> traitement local -> file persistante -> Cloud.

Rôle :
  1. reçoit les mesures des capteurs (broker MQTT local, QoS 1)
  2. traitement local :
       - validation (valeurs hors plage rejetées = filtrage)
       - anonymisation (position GPS précise -> zone ~1 km) : donnée sensible
         filtrée AVANT de quitter le site
       - décision locale : valeur > seuil => alerte prioritaire, levée même
         si le WAN est coupé
  3. stocke chaque événement dans une file SQLite persistante (outbox) :
       - survit à un redémarrage de la passerelle
       - déduplication par event_id (QoS 1 = "au moins une fois")
       - capacité bornée : si pleine, on jette d'abord les événements
         non prioritaires les plus anciens (et on le journalise)
  4. un thread "forwarder" envoie des lots signés (HMAC) au Cloud, avec
     reprise exponentielle plafonnée en cas d'échec ; les alertes partent
     en premier.

Horodatages ajoutés : t_edge_rx (réception), t_first_try (1re tentative
d'envoi), t_edge_tx (tentative qui a réussi), attempts.
La passerelle tient aussi la liste des périodes où l'envoi échouait
(liaison montante en panne) avec leur cause ("wan" | "cloud"). Pour chaque
événement, t_blocked = durée de son séjour en file qui chevauche une panne,
blocked_cause = cause correspondante. L'outil SLO retire ce temps du
segment Edge et l'attribue au segment réellement fautif.
De même, la passerelle écrit un battement de cœur dans SQLite ; au
redémarrage elle connaît sa propre période d'arrêt. t_edge_down = part du
délai t_pub -> t_edge_rx due à cet arrêt (attribuée à l'Edge et non au
broker).

Endpoints HTTP (port EDGE_HTTP_PORT, défaut 9101) :
  GET  /metrics   Prometheus
  GET  /health    état JSON
  POST /admin/capacity?max_queue=N   (en-tête X-Admin-Token) -> émule un
       stockage Edge saturé
"""
from __future__ import annotations

import csv
import gzip
import json
import os
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import httpx
import paho.mqtt.client as mqtt
from prometheus_client import (CONTENT_TYPE_LATEST, Counter, Gauge, Histogram,
                               generate_latest)

from .common import dumps, env, env_float, env_int, now, setup_logging, sign

log = setup_logging("edge")

# ------------------------------ configuration -----------------------------
NODE_ID = env("NODE_ID", "edge-01")
NODE_SECRET = env("NODE_SECRET", "change-me")
MQTT_HOST = env("MQTT_HOST", "localhost")
MQTT_PORT = env_int("MQTT_PORT", 1883)
CLOUD_URL = env("CLOUD_URL", "http://localhost:8080")  # via l'émulateur WAN
DATA_DIR = env("EDGE_DATA_DIR", "data/edge")
HTTP_PORT = env_int("EDGE_HTTP_PORT", 9101)
ADMIN_TOKEN = env("ADMIN_TOKEN", "admin-token")
BATCH_SIZE = env_int("BATCH_SIZE", 100)
MAX_QUEUE = env_int("MAX_QUEUE", 200_000)
ALERT_THRESHOLD = env_float("ALERT_THRESHOLD", 40.0)
VALID_MIN, VALID_MAX = env_float("VALID_MIN", -40.0), env_float("VALID_MAX", 90.0)
SEND_TIMEOUT = env_float("SEND_TIMEOUT_S", 3.0)
BACKOFF_MAX = env_float("BACKOFF_MAX_S", 2.0)
# Efficacité réseau : lots compressés (gzip) avant le WAN. WAN_COMPRESS=0 pour
# mesurer le cas sans compression (scénario nominal_sans_compression).
WAN_COMPRESS = env("WAN_COMPRESS", "1") not in ("0", "false", "no")

# --------------------------------- métriques ------------------------------
M_RX = Counter("edge_received_total", "Événements reçus du broker MQTT")
M_DUP = Counter("edge_duplicates_total", "Doublons MQTT ignorés")
M_FWD = Counter("edge_forwarded_total", "Événements acceptés par le Cloud")
M_DROP = Counter("edge_dropped_total", "Événements jetés par l'Edge", ["reason"])
M_PAYLOAD = Counter("edge_wan_payload_bytes_total",
                    "Octets des lots envoyés au Cloud : avant (raw) / après (sent) compression",
                    ["stage"])
M_REQS = Counter("edge_wan_requests_total", "Requêtes d'envoi de lot vers le Cloud")
M_ALERT = Counter("edge_local_alerts_total", "Alertes décidées localement")
M_ERR = Counter("edge_forward_errors_total", "Échecs d'envoi", ["cause"])
M_BACKLOG = Gauge("edge_backlog", "Événements en attente dans la file locale")
M_CAP = Gauge("edge_queue_capacity", "Capacité de la file locale")
M_CLOUD_OK = Gauge("edge_cloud_reachable", "1 si le dernier envoi a réussi")
M_MQTT_OK = Gauge("edge_mqtt_connected", "1 si connecté au broker")
M_PROC = Histogram("edge_processing_seconds", "Traitement local par événement",
                   buckets=(.0005, .001, .002, .005, .01, .02, .05, .1))
M_BATCH = Histogram("edge_batch_send_seconds", "Durée d'un envoi de lot",
                    buckets=(.01, .025, .05, .1, .25, .5, 1, 2, 5))


class Outbox:
    """File persistante SQLite, partagée entre le thread MQTT et le forwarder."""

    def __init__(self, path: str, max_queue: int):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS outbox(
            event_id TEXT PRIMARY KEY, priority INTEGER, payload TEXT,
            t_edge_rx REAL, t_first_try REAL, attempts INTEGER DEFAULT 0,
            blocked_cause TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_order ON outbox(priority DESC, t_edge_rx)")
        # mémoire des event_id déjà transmis (dédup après envoi)
        self.db.execute("CREATE TABLE IF NOT EXISTS sent_ids(event_id TEXT PRIMARY KEY, t REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v REAL)")
        self.lock = threading.Lock()
        self.max_queue = max_queue
        self.count = self.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]
        M_BACKLOG.set(self.count)
        M_CAP.set(max_queue)
        self.drops_path = os.path.join(os.path.dirname(path), "edge_drops.csv")
        if not os.path.exists(self.drops_path):
            with open(self.drops_path, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(["event_id", "t", "reason"])

    def _log_drop(self, event_id: str, reason: str) -> None:
        M_DROP.labels(reason).inc()
        with open(self.drops_path, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([event_id, f"{now():.6f}", reason])

    def push(self, event: dict, priority: int) -> bool:
        with self.lock:
            if self.db.execute("SELECT 1 FROM sent_ids WHERE event_id=?",
                               (event["event_id"],)).fetchone():
                M_DUP.inc()
                return False
            if self.count >= self.max_queue:
                victim = self.db.execute(
                    "SELECT event_id FROM outbox WHERE priority=0 ORDER BY t_edge_rx LIMIT 1"
                ).fetchone()
                if victim is None:  # file pleine d'alertes : on refuse le nouvel événement
                    self._log_drop(event["event_id"], "edge_storage_full")
                    return False
                self.db.execute("DELETE FROM outbox WHERE event_id=?", victim)
                self.count -= 1
                self._log_drop(victim[0], "edge_storage_full")
            cur = self.db.execute(
                "INSERT OR IGNORE INTO outbox(event_id, priority, payload, t_edge_rx) "
                "VALUES(?,?,?,?)",
                (event["event_id"], priority, json.dumps(event), event["t_edge_rx"]))
            if cur.rowcount == 0:
                M_DUP.inc()
                return False
            self.count += 1
            M_BACKLOG.set(self.count)
            return True

    def take_batch(self, n: int) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT event_id, payload, t_first_try, attempts, blocked_cause "
                "FROM outbox ORDER BY priority DESC, t_edge_rx LIMIT ?", (n,)).fetchall()
            if not rows:
                return []
            t = now()
            ids = [r[0] for r in rows]
            q = ",".join("?" * len(ids))
            self.db.execute(
                f"UPDATE outbox SET t_first_try=COALESCE(t_first_try, ?), "
                f"attempts=attempts+1 WHERE event_id IN ({q})", (t, *ids))
        batch = []
        for event_id, payload, t_first, attempts, cause in rows:
            ev = json.loads(payload)
            ev["t_first_try"] = t_first if t_first is not None else t
            ev["attempts"] = attempts + 1
            ev["blocked_cause"] = cause or ""
            batch.append(ev)
        return batch

    def ack(self, ids: list[str]) -> None:
        with self.lock:
            q = ",".join("?" * len(ids))
            cur = self.db.execute(f"DELETE FROM outbox WHERE event_id IN ({q})", ids)
            t = now()
            self.db.executemany("INSERT OR IGNORE INTO sent_ids VALUES(?,?)",
                                [(i, t) for i in ids])
            # purge de la mémoire de dédup au-delà de 10 minutes
            self.db.execute("DELETE FROM sent_ids WHERE t < ?", (t - 600,))
            self.count -= cur.rowcount
            M_BACKLOG.set(self.count)

    def heartbeat(self) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES('heartbeat', ?)", (now(),))

    def last_heartbeat(self) -> float | None:
        row = self.db.execute("SELECT v FROM meta WHERE k='heartbeat'").fetchone()
        return row[0] if row else None

    def set_capacity(self, n: int) -> None:
        with self.lock:
            self.max_queue = n
            M_CAP.set(n)
            # si la file dépasse la nouvelle capacité, on évince les plus anciens
            excess = self.count - n
            if excess > 0:
                victims = self.db.execute(
                    "SELECT event_id FROM outbox WHERE priority=0 ORDER BY t_edge_rx LIMIT ?",
                    (excess,)).fetchall()
                for (v,) in victims:
                    self.db.execute("DELETE FROM outbox WHERE event_id=?", (v,))
                    self._log_drop(v, "edge_storage_full")
                self.count -= len(victims)
                M_BACKLOG.set(self.count)


def process(event: dict) -> tuple[dict | None, int]:
    """Traitement local. Retourne (événement filtré, priorité) ou (None, 0) si rejeté."""
    value = event.get("value")
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not VALID_MIN <= value <= VALID_MAX):
        return None, 0
    lat, lon = event.pop("lat", None), event.pop("lon", None)
    if lat is not None and lon is not None:
        event["zone"] = f"{round(lat, 2)},{round(lon, 2)}"  # ~1 km, plus de position exacte
    priority = 1 if value > ALERT_THRESHOLD else 0
    event["alert"] = bool(priority)
    if priority:
        M_ALERT.inc()  # décision locale : fonctionnerait même WAN coupé
    return event, priority


class Gateway:
    def __init__(self):
        self.outbox = Outbox(os.path.join(DATA_DIR, "outbox.db"), MAX_QUEUE)
        self.running = True
        self.mqtt_ok = False
        self.cloud_ok = False
        self.http = httpx.Client(timeout=SEND_TIMEOUT)
        self.outages: list[tuple[float, float, str]] = []  # (début, fin, cause)
        self.outage_start: float | None = None
        self.outage_cause = ""
        last = self.outbox.last_heartbeat()
        self.downtime = (last, now()) if last else None  # arrêt précédent de l'Edge
        if self.downtime:
            log.warning("redémarrage : Edge arrêtée pendant %.1f s",
                        self.downtime[1] - self.downtime[0])
            path = os.path.join(DATA_DIR, "edge_downtime.csv")
            new = not os.path.exists(path)
            with open(path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["t_start", "t_end"])
                w.writerow([f"{self.downtime[0]:.6f}", f"{self.downtime[1]:.6f}"])
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"edge-gw-{NODE_ID}", clean_session=False)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=4)

    # ---- MQTT ----
    def on_connect(self, client, userdata, flags, reason_code, properties):
        log.info("connecté au broker MQTT (%s)", reason_code)
        self.mqtt_ok = True
        M_MQTT_OK.set(1)
        client.subscribe("sensors/+/telemetry", qos=1)

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        log.warning("déconnecté du broker MQTT (%s)", reason_code)
        self.mqtt_ok = False
        M_MQTT_OK.set(0)

    def on_message(self, client, userdata, msg):
        # Une exception non attrapée ici arrêterait la boucle MQTT (paho) :
        # un seul capteur défaillant ou malveillant ferait tomber la passerelle.
        try:
            self.handle(msg.payload)
        except Exception:  # noqa: BLE001
            M_DROP.labels("error").inc()
            log.exception("message ignoré (erreur de traitement)")

    def handle(self, payload: bytes) -> None:
        t_rx = now()
        M_RX.inc()
        try:
            event = json.loads(payload)
        except ValueError:
            M_DROP.labels("malformed").inc()
            return
        if (not isinstance(event, dict) or not isinstance(event.get("event_id"), str)
                or not 0 < len(event["event_id"]) <= 64):
            M_DROP.labels("malformed").inc()
            return
        event["t_edge_rx"] = t_rx
        event["t_edge_down"] = 0.0
        if self.downtime and isinstance(event.get("t_pub"), (int, float)):
            overlap = min(self.downtime[1], t_rx) - max(self.downtime[0], event["t_pub"])
            event["t_edge_down"] = max(overlap, 0.0)
        with M_PROC.time():
            filtered, priority = process(event)
            if filtered is None:
                self.outbox._log_drop(event.get("event_id", "?"), "filtered_invalid")  # noqa: SLF001
                return
            self.outbox.push(filtered, priority)

    # ---- envoi vers le Cloud ----
    @staticmethod
    def classify(exc: Exception | None, status: int | None) -> str:
        """Cause d'un échec : délai réseau => WAN ; refus / 5xx => Cloud."""
        if status is not None:  # le Cloud a répondu, mais par une erreur
            return "cloud"
        if isinstance(exc, (httpx.ConnectTimeout, httpx.ReadTimeout,
                            httpx.WriteTimeout, httpx.PoolTimeout)):
            return "wan"
        if isinstance(exc, httpx.ConnectError) and "refused" in str(exc).lower():
            return "cloud"
        return "wan"

    def blocked_time(self, t_rx: float, t_tx: float) -> tuple[float, str]:
        """Temps passé en file pendant une panne de la liaison montante."""
        per_cause: dict[str, float] = {}
        for start, end, cause in self.outages:
            overlap = min(end, t_tx) - max(start, t_rx)
            if overlap > 0:
                per_cause[cause] = per_cause.get(cause, 0.0) + overlap
        if not per_cause:
            return 0.0, ""
        cause = max(per_cause, key=per_cause.get)
        return sum(per_cause.values()), cause

    def forwarder(self):
        backoff = 0.1
        while self.running:
            batch = self.outbox.take_batch(BATCH_SIZE)
            if not batch:
                time.sleep(0.01)
                continue
            t_tx = now()
            if self.outage_start is not None:
                # si cet envoi réussit, la panne en cours se termine à t_tx
                self.outages.append((self.outage_start, t_tx, self.outage_cause))
            for ev in batch:
                ev["t_edge_tx"] = t_tx
                ev["t_blocked"], cause = self.blocked_time(ev["t_edge_rx"], t_tx)
                ev["blocked_cause"] = cause
            if self.outage_start is not None:
                self.outages.pop()
            raw = dumps({"node_id": NODE_ID, "events": batch})
            # la signature couvre les octets réellement transmis (après gzip)
            body = gzip.compress(raw, compresslevel=6, mtime=0) if WAN_COMPRESS else raw
            ts = f"{t_tx:.6f}"
            headers = {"Content-Type": "application/json", "X-Node-Id": NODE_ID,
                       "X-Timestamp": ts, "X-Signature": sign(NODE_SECRET, ts, body)}
            if WAN_COMPRESS:
                headers["Content-Encoding"] = "gzip"
            M_PAYLOAD.labels("raw").inc(len(raw))
            M_PAYLOAD.labels("sent").inc(len(body))
            M_REQS.inc()
            ids = [e["event_id"] for e in batch]
            status, exc = None, None
            try:
                with M_BATCH.time():
                    r = self.http.post(f"{CLOUD_URL}/ingest", content=body, headers=headers)
                if r.status_code == 200:
                    if self.outage_start is not None:  # fin de panne
                        self.outages.append((self.outage_start, t_tx, self.outage_cause))
                        self.outages = self.outages[-200:]
                        self.outage_start = None
                    self.outbox.ack(ids)
                    M_FWD.inc(len(ids))
                    if not self.cloud_ok:
                        log.info("Cloud joignable à nouveau, reprise de l'envoi")
                    self.cloud_ok = True
                    M_CLOUD_OK.set(1)
                    backoff = 0.1
                    continue
                status = r.status_code
            except httpx.HTTPError as e:
                exc = e
            cause = self.classify(exc, status)
            if self.outage_start is None:
                self.outage_start, self.outage_cause = t_tx, cause
            M_ERR.labels(cause).inc()
            if self.cloud_ok:
                log.warning("échec d'envoi (%s : %s) -> mise en file locale",
                            cause, status or type(exc).__name__)
            self.cloud_ok = False
            M_CLOUD_OK.set(0)
            time.sleep(backoff)
            backoff = min(backoff * 2, BACKOFF_MAX)

    # ---- HTTP admin / metrics ----
    def serve_http(self):
        gw = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body: bytes, ctype="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = urlparse(self.path).path
                if path == "/metrics":
                    self._send(200, generate_latest(), CONTENT_TYPE_LATEST)
                elif path == "/health":
                    self._send(200, dumps({
                        "node_id": NODE_ID, "mqtt_connected": gw.mqtt_ok,
                        "cloud_reachable": gw.cloud_ok, "backlog": gw.outbox.count,
                        "capacity": gw.outbox.max_queue}))
                else:
                    self._send(404, b"{}")

            def do_POST(self):
                u = urlparse(self.path)
                if self.headers.get("X-Admin-Token") != ADMIN_TOKEN:
                    return self._send(403, b'{"error":"forbidden"}')
                if u.path == "/admin/capacity":
                    n = int(parse_qs(u.query).get("max_queue", [MAX_QUEUE])[0])
                    gw.outbox.set_capacity(n)
                    log.warning("capacité de la file Edge fixée à %d", n)
                    return self._send(200, dumps({"capacity": n}))
                self._send(404, b"{}")

        ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), Handler).serve_forever()

    def heartbeat_loop(self):
        while self.running:
            self.outbox.heartbeat()
            time.sleep(0.5)

    def run(self):
        log.info("passerelle %s : MQTT %s:%d -> %s (file %s, capacité %d)",
                 NODE_ID, MQTT_HOST, MQTT_PORT, CLOUD_URL, DATA_DIR, MAX_QUEUE)
        threading.Thread(target=self.serve_http, daemon=True).start()
        threading.Thread(target=self.forwarder, daemon=True).start()
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        self.client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=10)
        self.client.loop_forever(retry_first_connection=True)


def main():
    Gateway().run()


if __name__ == "__main__":
    main()
