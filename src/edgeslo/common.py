"""Fonctions partagées par tous les composants EdgeSLO.

- horloge (secondes epoch, float)
- signature HMAC des lots Edge -> Cloud (identité des nœuds)
- lecture de la configuration depuis les variables d'environnement
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time


def now() -> float:
    """Horodatage en secondes depuis l'epoch (précision microseconde).

    Sur un déploiement multi-machines, les horloges Edge et Cloud doivent être
    synchronisées (chrony/NTP, installé par Ansible) sinon T_WAN est faussé.
    """
    return time.time()


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"Variable d'environnement obligatoire manquante : {name}")
    return value


def env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def env_float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def setup_logging(component: str) -> logging.Logger:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format=f"%(asctime)s [{component}] %(levelname)s %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return logging.getLogger(component)


# --------------------------------------------------------------------------
# Identité des nœuds : chaque lot envoyé au Cloud est signé
#   signature = HMAC-SHA256(secret_du_noeud, timestamp + "." + corps)
# Le secret n'est JAMAIS dans l'image : il est injecté par variable
# d'environnement (fichier .env généré par Ansible depuis un vault).
# --------------------------------------------------------------------------

def sign(secret: str, timestamp: str, body: bytes) -> str:
    msg = timestamp.encode() + b"." + body
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify(secret: str, timestamp: str, body: bytes, signature: str,
           max_skew_s: float = 300.0) -> bool:
    try:
        ts = float(timestamp)
    except ValueError:
        return False
    if abs(now() - ts) > max_skew_s:  # protection anti-rejeu
        return False
    expected = sign(secret, timestamp, body)
    return hmac.compare_digest(expected, signature)


def parse_node_secrets(raw: str) -> dict[str, str]:
    """"edge-01:secretA,edge-02:secretB" -> {"edge-01": "secretA", ...}"""
    secrets: dict[str, str] = {}
    for item in filter(None, (p.strip() for p in raw.split(","))):
        node, _, secret = item.partition(":")
        if not secret:
            raise ValueError(f"Entrée NODE_SECRETS invalide : {item!r}")
        secrets[node] = secret
    return secrets


def dumps(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode()
