"""Émulateur de lien WAN (proxy HTTP placé entre l'Edge et le Cloud).

Pourquoi : `tc netem` exige les droits root/NET_ADMIN sur la machine. Ce proxy
permet d'injecter les mêmes perturbations depuis n'importe où, de façon
reproductible et pilotable par API. Sur les vraies machines de démo, on peut
utiliser en plus faults/netem.sh (vrai tc netem sur l'interface réseau).

Modèle du lien :
  - délai aller-retour supplémentaire  delay_ms (+ jitter_ms)
  - pertes de paquets loss_pct : TCP retransmet, donc chaque paquet perdu
    ajoute un RTO (200 ms) au transfert, comme sur un vrai lien
  - débit rate_kbps : temps de sérialisation = octets*8/débit ; le lien est
    partagé (une seule requête transmise à la fois)
  - down=true : coupure totale, la requête reste sans réponse (le client
    finit en timeout, comme lors d'une vraie coupure)

API de contrôle (en-tête X-Admin-Token) :
  GET  /_wan/config
  POST /_wan/config   {"delay_ms":100,"loss_pct":1,"rate_kbps":5000,"down":false}
Tout le reste est relayé vers WAN_UPSTREAM.
"""
from __future__ import annotations

import asyncio
import math
import random

import httpx
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .common import env, env_float, setup_logging

log = setup_logging("wan")

UPSTREAM = env("WAN_UPSTREAM", "http://localhost:8000")
ADMIN_TOKEN = env("ADMIN_TOKEN", "admin-token")
MSS = 1448
RTO_S = 0.2

config = {
    "delay_ms": env_float("WAN_DELAY_MS", 0.0),
    "jitter_ms": env_float("WAN_JITTER_MS", 0.0),
    "loss_pct": env_float("WAN_LOSS_PCT", 0.0),
    "rate_kbps": env_float("WAN_RATE_KBPS", 5000.0),  # 5 Mbit/s par défaut (contexte du SLO)
    "down": False,
}

M_REQ = Counter("wan_requests_total", "Requêtes relayées", ["result"])
M_BYTES = Counter("wan_bytes_total", "Octets transférés sur le WAN", ["direction"])
M_DOWN = Gauge("wan_down", "1 si le lien WAN est coupé")
M_DELAY = Gauge("wan_delay_ms", "Délai injecté")
M_LOSS = Gauge("wan_loss_pct", "Pertes injectées")
M_RATE = Gauge("wan_rate_kbps", "Débit du lien")

link_lock = asyncio.Lock()
client = httpx.AsyncClient(timeout=10.0)


def _publish_gauges():
    M_DOWN.set(1 if config["down"] else 0)
    M_DELAY.set(config["delay_ms"])
    M_LOSS.set(config["loss_pct"])
    M_RATE.set(config["rate_kbps"])


_publish_gauges()


def transfer_time(nbytes: int) -> float:
    """Temps passé sur le lien pour transférer nbytes (sérialisation + retransmissions)."""
    rate_bps = max(config["rate_kbps"], 1.0) * 1000.0
    serial = nbytes * 8.0 / rate_bps
    packets = max(1, math.ceil(nbytes / MSS))
    p = config["loss_pct"] / 100.0
    lost = sum(1 for _ in range(packets) if random.random() < p) if p > 0 else 0
    return serial + lost * RTO_S


def one_way_delay() -> float:
    d = config["delay_ms"] + random.uniform(-config["jitter_ms"], config["jitter_ms"])
    return max(d, 0.0) / 2000.0  # delay_ms est un RTT ajouté : moitié par sens


async def control(request: Request) -> Response:
    if request.headers.get("X-Admin-Token") != ADMIN_TOKEN:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    if request.method == "POST":
        new = await request.json()
        for k, v in new.items():
            if k in config:
                config[k] = bool(v) if k == "down" else float(v)
        _publish_gauges()
        log.warning("nouvelle configuration WAN : %s", config)
    return JSONResponse(config)


async def metrics(_: Request) -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


async def relay(request: Request) -> Response:
    if config["down"]:
        M_REQ.labels("blackholed").inc()
        await asyncio.sleep(30)  # aucun paquet ne passe : le client tombe en timeout
        return Response(status_code=504)
    body = await request.body()
    # aller : délai + sérialisation sur un lien partagé
    await asyncio.sleep(one_way_delay())
    async with link_lock:
        await asyncio.sleep(transfer_time(len(body) + 300))
    M_BYTES.labels("up").inc(len(body))
    headers = {k: v for k, v in request.headers.items()
               if k.lower() not in ("host", "content-length")}
    try:
        r = await client.request(request.method, UPSTREAM + request.url.path,
                                 params=request.query_params, content=body,
                                 headers=headers)
    except httpx.HTTPError as e:
        M_REQ.labels("upstream_error").inc()
        # le WAN fonctionne mais le Cloud ne répond pas
        return JSONResponse({"error": f"upstream: {type(e).__name__}"}, status_code=502)
    # retour
    await asyncio.sleep(one_way_delay() + transfer_time(len(r.content) + 300))
    M_BYTES.labels("down").inc(len(r.content))
    M_REQ.labels("ok").inc()
    return Response(r.content, status_code=r.status_code,
                    media_type=r.headers.get("content-type"))


app = Starlette(routes=[
    Route("/_wan/config", control, methods=["GET", "POST"]),
    Route("/_wan/metrics", metrics),
    Route("/{path:path}", relay, methods=["GET", "POST", "PUT", "DELETE"]),
])


def main():
    import uvicorn
    port = int(env("WAN_PORT", "8080"))
    log.info("émulateur WAN :%d -> %s, config %s", port, UPSTREAM, config)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    main()
