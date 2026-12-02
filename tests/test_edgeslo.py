"""Tests unitaires EdgeSLO :  pytest -q"""
import argparse
import types

import numpy as np
import pandas as pd
import pytest

from edgeslo import common, edge_gateway, slo_check


# ----------------------------- sécurité ---------------------------------
def test_signature_valide_et_falsifiee():
    ts = f"{common.now():.6f}"
    body = b'{"events":[]}'
    sig = common.sign("s3cret", ts, body)
    assert common.verify("s3cret", ts, body, sig)
    assert not common.verify("autre", ts, body, sig)            # mauvais secret
    assert not common.verify("s3cret", ts, body + b" ", sig)    # corps modifié


def test_anti_rejeu():
    old = f"{common.now() - 3600:.6f}"
    sig = common.sign("s", old, b"x")
    assert not common.verify("s", old, b"x", sig)


def test_parse_node_secrets():
    assert common.parse_node_secrets("a:1, b:2") == {"a": "1", "b": "2"}
    with pytest.raises(ValueError):
        common.parse_node_secrets("sans-secret")


# ----------------------------- Edge -------------------------------------
def test_traitement_local_anonymise_et_priorise():
    ev, prio = edge_gateway.process({"event_id": "e", "value": 55.0,
                                     "lat": 3.848123, "lon": 11.502456})
    assert "lat" not in ev and "lon" not in ev and ev["zone"] == "3.85,11.5"
    assert prio == 1 and ev["alert"]
    assert edge_gateway.process({"event_id": "e", "value": 999})[0] is None


def _ev(i, prio=0, t=0.0):
    return {"event_id": f"e{i}", "value": 1.0, "t_edge_rx": t + i}


def test_outbox_dedup(tmp_path):
    ob = edge_gateway.Outbox(str(tmp_path / "o.db"), 100)
    assert ob.push(_ev(1), 0)
    assert not ob.push(_ev(1), 0)       # doublon MQTT
    batch = ob.take_batch(10)
    ob.ack([e["event_id"] for e in batch])
    assert not ob.push(_ev(1), 0)       # déjà transmis
    assert ob.count == 0


def test_outbox_capacite_evince_les_moins_prioritaires(tmp_path):
    ob = edge_gateway.Outbox(str(tmp_path / "o.db"), 3)
    ob.push(_ev(1), 1)  # alerte
    ob.push(_ev(2), 0)
    ob.push(_ev(3), 0)
    ob.push(_ev(4), 0)  # file pleine -> e2 (plus ancien non prioritaire) évincé
    ids = [e["event_id"] for e in ob.take_batch(10)]
    assert ids[0] == "e1" and "e2" not in ids and len(ids) == 3
    drops = pd.read_csv(ob.drops_path)
    assert list(drops["event_id"]) == ["e2"]


def test_outbox_persiste_apres_redemarrage(tmp_path):
    p = str(tmp_path / "o.db")
    edge_gateway.Outbox(p, 10).push(_ev(1), 0)
    assert edge_gateway.Outbox(p, 10).count == 1


def test_temps_bloque_par_cause():
    fake = types.SimpleNamespace(outages=[(10.0, 20.0, "wan"), (30.0, 31.0, "cloud")])
    t, cause = edge_gateway.Gateway.blocked_time(fake, 5.0, 40.0)
    assert t == pytest.approx(11.0) and cause == "wan"
    assert edge_gateway.Gateway.blocked_time(fake, 21.0, 29.0) == (0.0, "")


# ----------------------------- outil SLO --------------------------------
def _synthetic(tmp_path, n=3000, slow=None, lose=None, drop=False):
    """100 ev/s pendant n/100 s ; slow=(t0,t1) ajoute 5 s de WAN ; lose=(t0,t1) perd tout."""
    rng = np.random.default_rng(0)
    t_gen = 1000 + np.arange(n) / 100
    ids = [f"e{i}" for i in range(n)]
    sent = pd.DataFrame({"event_id": ids, "sensor_id": [f"s{i % 100}" for i in range(n)],
                         "seq": np.arange(n) // 100, "t_gen": t_gen})
    t_pub = t_gen + .002
    t_rx = t_pub + .001
    t_tx = t_rx + .005 + rng.exponential(.002, n)
    blocked = np.zeros(n)
    cause = np.array([""] * n, dtype=object)
    if slow:
        m = (t_gen >= slow[0]) & (t_gen < slow[1])
        t_tx[m] += 5
        blocked[m] = 5
        cause[m] = "wan"
    t_crx = t_tx + .004
    t_st = t_crx + .001
    ev = pd.DataFrame({"event_id": ids, "t_pub": t_pub, "t_edge_rx": t_rx, "t_first_try": t_tx,
                       "t_edge_tx": t_tx, "t_blocked": blocked, "blocked_cause": cause,
                       "t_edge_down": 0.0, "t_cloud_rx": t_crx, "t_stored": t_st})
    drops = pd.DataFrame(columns=["event_id", "t", "reason"])
    if lose:
        m = (t_gen >= lose[0]) & (t_gen < lose[1])
        if drop:
            drops = pd.DataFrame({"event_id": np.array(ids)[m], "t": 0, "reason": "edge_storage_full"})
        ev = ev[~m]
    sent.to_csv(tmp_path / "sent.csv", index=False)
    ev.to_csv(tmp_path / "events.csv", index=False)
    drops.to_csv(tmp_path / "drops.csv", index=False)
    pd.DataFrame([{"t_start": 1010, "t_end": 1015, "type": "test", "params": ""}]).to_csv(
        tmp_path / "faults.csv", index=False)
    return argparse.Namespace(events=str(tmp_path / "events.csv"), sent=str(tmp_path / "sent.csv"),
                              faults=str(tmp_path / "faults.csv"), drops=str(tmp_path / "drops.csv"),
                              resources=None, edge_downtime=None,
                              slo="slo/slo.yaml", out=str(tmp_path / "out"), name="test")


def test_slo_respecte_en_nominal(tmp_path):
    s = slo_check.run(_synthetic(tmp_path))
    assert s["respected"] and not s["incidents"] and s["p99"] < .05


def test_violation_attribuee_au_wan(tmp_path):
    s = slo_check.run(_synthetic(tmp_path, slow=(1010, 1015)))
    assert not s["respected"]
    assert len(s["incidents"]) == 1
    inc = s["incidents"][0]
    assert inc["responsible"] == "wan"
    assert inc["mttd_s"] is not None and inc["mttr_s"] >= inc["mttd_s"]


def test_pertes_attribuees_au_stockage_edge(tmp_path):
    s = slo_check.run(_synthetic(tmp_path, lose=(1010, 1012), drop=True))
    assert s["loss_pct"] > .1
    assert s["incidents"][0]["responsible"] == "edge"
    assert "saturé" in s["incidents"][0]["detail"]


# ----------------------------- robustesse -------------------------------
def test_message_mqtt_malforme_ne_fait_pas_planter_la_passerelle(tmp_path, monkeypatch):
    gw = types.SimpleNamespace(downtime=None,
                               outbox=edge_gateway.Outbox(str(tmp_path / "o.db"), 10))
    gw.handle = lambda payload: edge_gateway.Gateway.handle(gw, payload)
    msg = types.SimpleNamespace
    for payload in (b"pas du json", b"[1,2,3]", b'{"value": 3}', b'{"event_id": 12}',
                    b'{"event_id": "e1", "value": true}'):
        edge_gateway.Gateway.on_message(gw, None, None, msg(payload=payload))  # ne lève rien
    assert gw.outbox.count == 0
    edge_gateway.Gateway.on_message(gw, None, None, msg(payload=b'{"event_id":"ok","value":20}'))
    assert gw.outbox.count == 1


def test_cloud_refuse_lots_non_signes_ou_mal_formes(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUD_DB", str(tmp_path / "c.db"))
    monkeypatch.setenv("NODE_SECRETS", "edge-01:s3cret")
    from fastapi.testclient import TestClient
    from edgeslo import cloud_api  # 1er import : lit les variables ci-dessus
    c = TestClient(cloud_api.app)

    def post(body: bytes, secret="s3cret"):
        ts = f"{common.now():.6f}"
        return c.post("/ingest", content=body, headers={
            "X-Node-Id": "edge-01", "X-Timestamp": ts,
            "X-Signature": common.sign(secret, ts, body)})

    good = common.dumps({"node_id": "edge-01", "events": [{"event_id": "a", "t_gen": common.now()}]})
    assert post(good, secret="faux").status_code == 401
    assert post(b'{"node_id":"edge-01","events":"x"}').status_code == 400
    assert post(good).json() == {"accepted": 1, "duplicates": 0}
    assert post(good).json() == {"accepted": 0, "duplicates": 1}  # idempotent


# ------------------------ efficacité réseau et énergie ------------------------
def test_cloud_accepte_lots_gzip_signes_et_refuse_les_bombes(tmp_path, monkeypatch):
    import gzip
    monkeypatch.setenv("CLOUD_DB", str(tmp_path / "c.db"))
    monkeypatch.setenv("NODE_SECRETS", "edge-01:s3cret")
    from fastapi.testclient import TestClient
    from edgeslo import cloud_api
    c = TestClient(cloud_api.app)

    def post(body: bytes):
        ts = f"{common.now():.6f}"
        return c.post("/ingest", content=body, headers={
            "X-Node-Id": "edge-01", "X-Timestamp": ts, "Content-Encoding": "gzip",
            "X-Signature": common.sign("s3cret", ts, body)})  # signature sur les octets compressés

    raw = common.dumps({"node_id": "edge-01",
                        "events": [{"event_id": "gz-1", "t_gen": common.now()}]})
    assert post(gzip.compress(raw)).json()["accepted"] == 1
    assert post(b"pas du gzip").status_code == 400
    assert post(gzip.compress(raw)[:-6]).status_code == 400            # tronqué
    bomb = gzip.compress(b"0" * (cloud_api.MAX_DECOMPRESSED + 10))     # quelques Ko -> > 16 Mo
    assert len(bomb) < cloud_api.MAX_BODY and post(bomb).status_code == 413


def test_cpu_seconds_supporte_le_redemarrage_d_un_composant():
    res = pd.DataFrame({"t": [0, 1, 2, 3, 4], "component": ["cloud"] * 5,
                        "cpu_s": [1.0, 2.0, 3.0, 0.5, 1.5]})   # relancé entre t=2 et t=3
    assert slo_check.cpu_seconds(res)["cloud"] == pytest.approx(2.0 + 0.5 + 1.0)


def test_efficacite_energie_et_reseau():
    slo = {"energy": {"watts_per_busy_core": {"edge": 1.0, "cloud": 2.0},
                      "components": {"edge": ["broker", "edge"], "cloud": ["cloud"]}}}
    res = pd.DataFrame({"t": [0, 1] * 3, "component": ["broker", "broker", "edge", "edge", "cloud", "cloud"],
                        "cpu_s": [0, 1, 0, 3, 0, 5]})
    net = pd.DataFrame({"counter": ['edge_wan_payload_bytes_total{stage="raw"}',
                                    'edge_wan_payload_bytes_total{stage="sent"}',
                                    "edge_wan_requests_total", 'wan_bytes_total{direction="up"}'],
                        "value": [100_000, 20_000, 10, 20_000]})
    e = slo_check.compute_efficiency(slo, 1000, res, net, None)
    assert e["energy"]["joules"] == pytest.approx(4 * 1.0 + 5 * 2.0)
    assert e["energy"]["j_per_1000_events"] == pytest.approx(14.0)
    n = e["network"]
    assert n["compression_ratio"] == pytest.approx(5.0)
    assert n["wan_bytes_per_event"] == pytest.approx((20_000 + 300 * 10) / 1000)
    assert n["naive_bytes_per_event"] == pytest.approx((100_000 + 300 * 1000) / 1000)
    assert 90 < n["wan_volume_avoided_pct"] < 95
