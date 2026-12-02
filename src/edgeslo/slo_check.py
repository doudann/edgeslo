"""Outil de vérification de SLO (EdgeSLO / "SLATooling").

Entrées :
  --events   export du Cloud (GET /api/export.csv)       : ce qui est arrivé
  --sent     journal du générateur de charge (sent.csv)  : ce qui a été envoyé
  --faults   chronologie des perturbations injectées (faults.csv, optionnel)
  --drops    journal des rejets Edge (edge_drops.csv, optionnel)
  --resources échantillons CPU/mémoire des processus (optionnel)
  --slo      définition du SLO (slo/slo.yaml)

Pour chaque événement :
  T_total = T_capteur + T_réseau_local + T_edge + T_WAN + T_cloud
    T_capteur      = t_pub       - t_gen
    T_réseau_local = t_edge_rx   - t_pub - t_edge_down   (broker MQTT inclus)
    T_edge         = t_edge_tx   - t_edge_rx - t_blocked + t_edge_down
                     (traitement + attente en file hors panne aval)
    T_WAN          = t_cloud_rx  - t_edge_tx
    T_cloud        = t_stored    - t_cloud_rx
  t_blocked = temps passé en file Edge pendant une panne de la liaison
  montante (mesuré par l'Edge) ; il est rattaché au segment qui a causé
  la panne (blocked_cause = "wan" ou "cloud"). La somme reste donc exacte.

Le temps est découpé en fenêtres ; une fenêtre viole le SLO si la part
d'événements visibles sous le seuil est < objectif, ou si les pertes
dépassent le maximum. Les fenêtres en violation consécutives forment un
incident : on lui attribue le segment dont la latence a le plus augmenté
par rapport au régime nominal, on calcule MTTD/MTTR par rapport à la
perturbation injectée, l'impact utilisateur et une correction proposée.

Sorties (dossier --out) : rapport_slo.md, verdict.json, windows.csv,
events_joined.csv (données brutes), graphiques PNG.
Code retour : 0 = SLO respecté, 2 = SLO violé.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import pandas as pd
import yaml

SEGMENTS = ["capteur", "reseau_local", "edge", "wan", "cloud"]
SEG_LABEL = {"capteur": "Capteur", "reseau_local": "Réseau local / broker MQTT",
             "edge": "Passerelle Edge", "wan": "WAN", "cloud": "Cloud"}

CORRECTIONS = {
    "capteur": "Vérifier la charge CPU des capteurs / la fréquence d'échantillonnage.",
    "reseau_local": "Superviser le broker MQTT (redémarrage auto, healthcheck), "
                    "le doubler (bridge MQTT) et garder la file côté capteur (QoS 1).",
    "edge": "Augmenter la capacité de drainage de l'Edge (lots plus gros, plusieurs "
            "forwarders) et dimensionner le stockage local pour la durée de coupure visée.",
    "edge_storage": "Agrandir le stockage local de l'Edge, compresser/agréger les "
                    "événements non prioritaires pendant les coupures et alerter à 80 % "
                    "de remplissage.",
    "wan": "Compresser et regrouper les lots, prioriser les alertes, réduire le timeout "
           "et la reprise exponentielle ; envisager un lien de secours (4G).",
    "cloud": "Redondance du service d'ingestion (2 instances + répartiteur), "
             "redémarrage automatique (restart: always / healthcheck) et alerte sur /health.",
    "edge_restart": "Utiliser un broker à sessions persistantes (mosquitto `persistence true`, "
                    "passerelle en `clean_session=False`) pour que les messages attendent la "
                    "passerelle ; redémarrage automatique en moins de 5 s ; passerelle de secours.",
    "lost": "Vérifier que la file Edge est vidée en fin de test et que la QoS 1 "
            "est active de bout en bout.",
}


def load_slo(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def pct(values: np.ndarray, q: float) -> float:
    return float(np.percentile(values, q)) if len(values) else float("nan")


def bootstrap_ci(values: np.ndarray, q: float, n_boot: int = 400,
                 seed: int = 42) -> tuple[float, float]:
    """Intervalle de confiance à 95 % d'un percentile (bootstrap)."""
    if len(values) < 20:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    sample = values if len(values) <= 20000 else rng.choice(values, 20000, replace=False)
    stats = [np.percentile(rng.choice(sample, len(sample)), q) for _ in range(n_boot)]
    return float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5))


def join_events(sent: pd.DataFrame, events: pd.DataFrame,
                drops: pd.DataFrame | None, threshold: float,
                downtime: pd.DataFrame | None = None) -> pd.DataFrame:
    ev = events.drop(columns=[c for c in ("sensor_id", "seq", "t_gen") if c in events],
                     errors="ignore")
    df = sent.merge(ev, on="event_id", how="left")
    df["received"] = df["t_stored"].notna()
    df["total"] = df["t_stored"] - df["t_gen"]
    df["capteur"] = df["t_pub"] - df["t_gen"]
    down = df["t_edge_down"].fillna(0) if "t_edge_down" in df else 0
    df["reseau_local"] = df["t_edge_rx"] - df["t_pub"] - down
    df["blocked"] = df["t_blocked"].fillna(0)
    df["edge"] = df["t_edge_tx"] - df["t_edge_rx"] - df["blocked"] + down
    df["wan"] = df["t_cloud_rx"] - df["t_edge_tx"]
    df["cloud"] = df["t_stored"] - df["t_cloud_rx"]
    # colonne souvent vide (float NaN) : passer en object avant fillna("") (pandas >= 3)
    cause = df["blocked_cause"].astype(object).fillna("").astype(str)
    df.loc[cause == "cloud", "cloud"] += df.loc[cause == "cloud", "blocked"]
    df.loc[cause != "cloud", "wan"] += df.loc[cause != "cloud", "blocked"].fillna(0)
    for s in SEGMENTS:  # petits écarts d'horloge négatifs -> 0
        df[s] = df[s].clip(lower=0)
    df["drop_reason"] = ""
    if drops is not None and len(drops):
        reasons = drops.drop_duplicates("event_id").set_index("event_id")["reason"]
        df["drop_reason"] = df["event_id"].map(reasons).fillna("")
    df["edge_was_down"] = False
    if downtime is not None and len(downtime):
        for _, d in downtime.iterrows():
            df.loc[(df["t_gen"] >= d["t_start"] - 1) & (df["t_gen"] <= d["t_end"]),
                   "edge_was_down"] = True
    df["status"] = np.where(~df["received"], "perdu",
                            np.where(df["total"] <= threshold, "ok", "en_retard"))
    # les rejets volontaires du filtrage local ne comptent pas comme pertes
    return df[df["drop_reason"] != "filtered_invalid"].reset_index(drop=True)


def evaluate_windows(df: pd.DataFrame, slo: dict, t0: float) -> pd.DataFrame:
    obj = slo["objective"]
    w = float(slo["evaluation"]["window_s"])
    df["window"] = ((df["t_gen"] - t0) // w).astype(int)
    rows = []
    for win, g in df.groupby("window"):
        rec = g[g["received"]]
        n = len(g)
        good = int((g["status"] == "ok").sum())
        lost = int((g["status"] == "perdu").sum())
        row = {"window": win, "t_start": t0 + win * w, "t_end": t0 + (win + 1) * w,
               "n": n, "ok": good, "late": int((g["status"] == "en_retard").sum()),
               "lost": lost, "good_ratio": good / n if n else 1.0,
               "loss_pct": 100.0 * lost / n if n else 0.0,
               "p50": pct(rec["total"].values, 50), "p95": pct(rec["total"].values, 95),
               "p99": pct(rec["total"].values, 99)}
        for s in SEGMENTS:
            row[f"mean_{s}"] = float(rec[s].mean()) if len(rec) else float("nan")
        row["violation"] = (row["good_ratio"] < obj["percentile"] / 100.0
                            or row["loss_pct"] > obj["max_loss_pct"])
        rows.append(row)
    return pd.DataFrame(rows)


def find_incidents(df: pd.DataFrame, win: pd.DataFrame, faults: pd.DataFrame | None,
                   slo: dict) -> list[dict]:
    thr = float(slo["objective"]["latency_threshold_s"])
    nominal = win[~win["violation"]]
    base = {s: float(nominal[f"mean_{s}"].median()) if len(nominal)
            else float(win[f"mean_{s}"].median()) for s in SEGMENTS}
    incidents = []
    viol = win[win["violation"]].sort_values("window")
    groups, current = [], []
    for _, r in viol.iterrows():
        if current and r["window"] - current[-1]["window"] > 2:  # tolère 1 fenêtre saine
            groups.append(current)
            current = []
        current.append(r)
    if current:
        groups.append(current)

    n_sensors = df["sensor_id"].nunique()
    for grp in groups:
        t_start, t_end = grp[0]["t_start"], grp[-1]["t_end"]
        g = df[(df["t_gen"] >= t_start) & (df["t_gen"] < t_end)]
        rec = g[g["received"]]
        excess = {s: (float(rec[s].mean()) - base[s]) if len(rec) else 0.0 for s in SEGMENTS}
        n_lost = int((g["status"] == "perdu").sum())
        n_late = int((g["status"] == "en_retard").sum())
        n_edge_drop = int((g["drop_reason"] == "edge_storage_full").sum())
        if n_lost > n_late and n_edge_drop >= 0.5 * n_lost:
            responsible, key = "edge", "edge_storage"
            detail = f"stockage Edge saturé : {n_edge_drop} événements évincés de la file"
        elif n_lost > n_late and (g.loc[g["status"] == "perdu", "edge_was_down"].mean() > .5):
            responsible, key = "edge", "edge_restart"
            detail = (f"passerelle Edge arrêtée : {n_lost} événements publiés pendant l'arrêt "
                      f"n'ont pas été conservés par le broker")
        elif n_lost > n_late:
            responsible, key = "inconnu", "lost"
            detail = "événements jamais arrivés au Cloud"
        else:
            responsible = max(excess, key=excess.get)
            key = responsible
            detail = (f"+{excess[responsible]:.2f} s de latence moyenne sur ce segment "
                      f"par rapport au régime nominal")
        fault = None
        if faults is not None and len(faults):
            cand = faults[(faults["t_start"] <= t_end) &
                          (faults["t_end"] + 2 * thr >= t_start - slo["evaluation"]["window_s"])]
            if len(cand):
                fault = cand.iloc[0].to_dict()
        # une fenêtre est jugeable quand son délai max (seuil) est écoulé :
        #  détection  = 1re fenêtre en violation jugée
        #  rétablissement = 1re fenêtre conforme suivante jugée
        w_s = float(slo["evaluation"]["window_s"])
        t_detect = grp[0]["t_end"] + thr
        t_recover = grp[-1]["t_end"] + w_s + thr
        inc = {
            "t_start": float(t_start), "t_end": float(t_end),
            "duration_s": float(t_end - t_start), "windows": len(grp),
            "responsible": responsible, "responsible_label": SEG_LABEL.get(responsible, responsible),
            "detail": detail, "excess_s": excess,
            "p50": pct(rec["total"].values, 50), "p95": pct(rec["total"].values, 95),
            "p99": pct(rec["total"].values, 99), "max_latency_s": float(rec["total"].max()) if len(rec) else float("nan"),
            "events": len(g), "late": n_late, "lost": n_lost,
            "sensors_affected_pct": 100.0 * g[g["status"] != "ok"]["sensor_id"].nunique() / max(n_sensors, 1),
            "correction": CORRECTIONS[key], "fault": None,
            "mttd_s": None, "mttr_s": None, "recovery_after_fault_s": None,
        }
        if fault:
            inc["fault"] = {k: (v if not isinstance(v, (np.floating,)) else float(v))
                            for k, v in fault.items()}
            inc["mttd_s"] = float(max(t_detect - fault["t_start"], 0))
            inc["mttr_s"] = float(t_recover - fault["t_start"])
            inc["recovery_after_fault_s"] = float(t_recover - fault["t_end"])
        incidents.append(inc)
    return incidents


def make_plots(df, win, incidents, faults, t0, thr, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rec = df[df["received"]]
    fig, ax = plt.subplots(figsize=(11, 4.2))
    sample = rec.sample(min(len(rec), 8000), random_state=1) if len(rec) else rec
    ax.scatter(sample["t_gen"] - t0, sample["total"], s=3, alpha=.35, color="#4c78a8",
               label="latence par événement")
    ax.plot(win["t_start"] - t0 + (win["t_end"] - win["t_start"]) / 2, win["p99"],
            color="#1b1b1b", lw=1.6, label="p99 par fenêtre")
    ax.axhline(thr, color="#d62728", ls="--", lw=1.2, label=f"seuil SLO {thr:g} s")
    if faults is not None:
        for _, f in faults.iterrows():
            ax.axvspan(f["t_start"] - t0, f["t_end"] - t0, color="#ff7f0e", alpha=.15)
            ax.text(f["t_start"] - t0, thr * 1.05,
                    f["type"], fontsize=8, color="#b35900")
    for inc in incidents:
        ax.axvspan(inc["t_start"] - t0, inc["t_end"] - t0, ymin=0, ymax=.04, color="#d62728")
    ax.set_yscale("log")
    ax.set_xlabel("temps depuis le début du test (s)")
    ax.set_ylabel("capteur → dashboard (s)")
    ax.set_title("Latence de bout en bout (orange : perturbation, rouge : violation SLO)")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=.3, which="both")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "latence_timeline.png"), dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 3.8))
    x = win["t_start"] - t0
    bottom = np.zeros(len(win))
    colors = ["#9ecae9", "#4c78a8", "#f58518", "#e45756", "#54a24b"]
    width = (win["t_end"] - win["t_start"]).iloc[0] * .9 if len(win) else 1
    for s, c in zip(SEGMENTS, colors):
        vals = win[f"mean_{s}"].fillna(0).values
        ax.bar(x, vals, width=width, bottom=bottom, color=c, label=SEG_LABEL[s], align="edge")
        bottom += vals
    ax.set_xlabel("temps (s)")
    ax.set_ylabel("latence moyenne (s)")
    ax.set_title("Décomposition de la latence par segment")
    ax.legend(fontsize=8, ncol=5, loc="upper left")
    ax.grid(alpha=.3, axis="y")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "segments.png"), dpi=130)
    plt.close(fig)

    if len(rec):
        fig, ax = plt.subplots(figsize=(6, 4))
        v = np.sort(rec["total"].values)
        ax.plot(v, np.arange(1, len(v) + 1) / len(v), color="#4c78a8")
        ax.axvline(thr, color="#d62728", ls="--")
        ax.axhline(.99, color="#888", ls=":")
        ax.set_xscale("log")
        ax.set_xlabel("latence (s)")
        ax.set_ylabel("fraction des événements")
        ax.set_title("Fonction de répartition de la latence")
        ax.grid(alpha=.3, which="both")
        fig.tight_layout()
        fig.savefig(os.path.join(out, "cdf.png"), dpi=130)
        plt.close(fig)


def fmt_s(v) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"{v * 1000:.0f} ms" if v < 1 else f"{v:.2f} s"


# ----------------------------- énergie et réseau ----------------------------
WAN_REQUEST_OVERHEAD_B = 300  # en-têtes HTTP + TCP/IP par requête (même modèle que wan_emulator)


def cpu_seconds(resources: pd.DataFrame) -> dict[str, float]:
    """CPU-s consommées par composant pendant l'essai.

    cpu_s est cumulatif par processus ; un composant relancé (panne injectée)
    repart de 0 : on additionne les incréments positifs, et la nouvelle valeur
    quand le compteur redescend.
    """
    out: dict[str, float] = {}
    for comp, g in resources.sort_values("t").groupby("component"):
        v = g["cpu_s"].to_numpy(dtype=float)
        if len(v) < 2:
            out[comp] = 0.0
            continue
        d = np.diff(v)
        out[comp] = float(np.where(d >= 0, d, v[1:]).sum())
    return out


def compute_efficiency(slo: dict, received: int, resources, network, measured) -> dict | None:
    """Énergie (modèle CPU, + mesure RAPL si disponible) et efficacité réseau."""
    conf = slo.get("energy", {})
    watts = conf.get("watts_per_busy_core", {})
    nodes = conf.get("components", {})
    eff: dict = {}
    if resources is not None and len(resources):
        cpu = cpu_seconds(resources)
        per_node = {}
        for node, comps in nodes.items():
            cs = sum(cpu.get(c, 0.0) for c in comps)
            j = cs * float(watts.get(node, 0.0))
            per_node[node] = {"components": comps, "cpu_s": cs, "watts_per_core": watts.get(node),
                              "joules": j, "j_per_1000_events": 1000 * j / max(received, 1)}
        total = sum(n["joules"] for n in per_node.values())
        eff["energy"] = {"model": "cpu_s x puissance dynamique par coeur", "nodes": per_node,
                         "cpu_s_by_component": cpu, "joules": total,
                         "j_per_1000_events": 1000 * total / max(received, 1)}
    if measured is not None and len(measured):
        j = float(measured["joules"].sum())
        eff.setdefault("energy", {})["measured_rapl_joules"] = j
        eff["energy"]["measured_rapl_j_per_1000_events"] = 1000 * j / max(received, 1)
    if network is not None and len(network):
        c = dict(zip(network["counter"], network["value"].astype(float)))

        def get(prefix):
            return sum(v for k, v in c.items() if k.startswith(prefix))
        raw = get('edge_wan_payload_bytes_total{stage="raw"}')
        sent = get('edge_wan_payload_bytes_total{stage="sent"}')
        reqs = get("edge_wan_requests_total")
        up = get('wan_bytes_total{direction="up"}')
        down = get('wan_bytes_total{direction="down"}')
        net = {"payload_raw_bytes": raw, "payload_sent_bytes": sent, "requests": reqs,
               "wan_up_bytes": up, "wan_down_bytes": down}
        if received and raw and reqs:
            actual = sent + WAN_REQUEST_OVERHEAD_B * reqs
            # référence naïve : un envoi HTTP par événement, sans lot ni compression
            naive = raw + WAN_REQUEST_OVERHEAD_B * received
            net.update({
                "compression_ratio": raw / sent if sent else None,
                "events_per_request": received / reqs,
                "wan_bytes_per_event": actual / received,
                "naive_bytes_per_event": naive / received,
                "wan_volume_avoided_pct": 100.0 * (1 - actual / naive),
            })
        eff["network"] = net
    return eff or None


def write_efficiency(L: list, eff: dict, slo: dict) -> None:
    L += ["## Énergie et efficacité réseau", ""]
    e = eff.get("energy")
    if e and "nodes" in e:
        L += ["Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif "
              "(hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le "
              "générateur de charge sont exclus : ce ne sont pas des composants du système.", "",
              "| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |",
              "|---|---|---|---|---|---|"]
        for node, n in e["nodes"].items():
            L.append(f"| {node} | {', '.join(n['components'])} | {n['cpu_s']:.1f} | "
                     f"{n['watts_per_core']} | {n['joules']:.1f} J | {n['j_per_1000_events']:.2f} |")
        L.append(f"| **Total** | | | | **{e['joules']:.1f} J** | **{e['j_per_1000_events']:.2f}** |")
        L.append("")
    if e and "measured_rapl_joules" in e:
        L += [f"Mesure Intel RAPL (package CPU entier, tous processus de la machine) : "
              f"{e['measured_rapl_joules']:.0f} J, soit {e['measured_rapl_j_per_1000_events']:.1f} J "
              "/ 1000 événements. Borne haute : inclut le système et les autres processus.", ""]
    n = eff.get("network")
    if n and "wan_bytes_per_event" in n:
        ratio = n["compression_ratio"] or 1.0
        L += ["| Réseau WAN (montant) | Valeur |", "|---|---|",
              f"| Charge utile avant compression | {n['payload_raw_bytes'] / 1e6:.2f} Mo |",
              f"| Charge utile envoyée | {n['payload_sent_bytes'] / 1e6:.2f} Mo "
              f"(compression × {ratio:.1f}) |",
              f"| Requêtes | {n['requests']:.0f} ({n['events_per_request']:.1f} événements / requête) |",
              f"| Octets WAN / événement | {n['wan_bytes_per_event']:.0f} o |",
              f"| Référence naïve (1 requête par événement, sans compression) | {n['naive_bytes_per_event']:.0f} o |",
              f"| **Volume WAN évité** | **{n['wan_volume_avoided_pct']:.1f} %** |",
              f"| Octets comptés par l'émulateur WAN (renvois compris) | {n['wan_up_bytes'] / 1e6:.2f} Mo |", "",
              f"Surcoût par requête modélisé : {WAN_REQUEST_OVERHEAD_B} o (en-têtes HTTP et TCP/IP).", ""]


def write_report(path, slo, summary, seg_table, incidents, faults, resources, t0, name):
    obj = slo["objective"]
    ctx = slo.get("context", {})
    L = [f"# Rapport SLO — {name}", "",
         f"**Verdict global : {'✅ SLO RESPECTÉ' if summary['respected'] else '❌ SLO VIOLÉ'}**", "",
         "## SLO évalué", "",
         f"> Sous {ctx.get('clients', '?')} clients et un WAN à {ctx.get('wan_mbit', '?')} Mbit/s, "
         f"{obj['percentile']:g} % des événements apparaissent dans le dashboard en moins de "
         f"{obj['latency_threshold_s']:g} s, avec moins de {obj['max_loss_pct']:g} % de pertes.", "",
         f"Fenêtre d'évaluation : {slo['evaluation']['window_s']} s.", "",
         "## Résultat global", "",
         "| Indicateur | Valeur | Objectif |", "|---|---|---|",
         f"| Événements envoyés | {summary['sent']} | |",
         f"| Reçus par le Cloud | {summary['received']} | |",
         f"| Part visible sous {obj['latency_threshold_s']:g} s | {summary['good_pct']:.2f} % | ≥ {obj['percentile']:g} % |",
         f"| Pertes | {summary['loss_pct']:.3f} % ({summary['lost']}) | < {obj['max_loss_pct']:g} % |",
         f"| p50 | {fmt_s(summary['p50'])} (IC95 {fmt_s(summary['p50_ci'][0])} – {fmt_s(summary['p50_ci'][1])}) | |",
         f"| p95 | {fmt_s(summary['p95'])} (IC95 {fmt_s(summary['p95_ci'][0])} – {fmt_s(summary['p95_ci'][1])}) | |",
         f"| p99 | {fmt_s(summary['p99'])} (IC95 {fmt_s(summary['p99_ci'][0])} – {fmt_s(summary['p99_ci'][1])}) | < {obj['latency_threshold_s']:g} s |",
         f"| Fenêtres en violation | {summary['violating_windows']} / {summary['windows']} | 0 |", "",
         "## Décomposition par segment (événements reçus)", "",
         "| Segment | p50 | p95 | p99 | Part moyenne |", "|---|---|---|---|---|"]
    for r in seg_table:
        L.append(f"| {r['label']} | {fmt_s(r['p50'])} | {fmt_s(r['p95'])} | {fmt_s(r['p99'])} | {r['share']:.1f} % |")
    L += ["", "![latence](latence_timeline.png)", "", "![segments](segments.png)", ""]
    if faults is not None and len(faults):
        L += ["## Perturbations injectées", "", "| Début (s) | Fin (s) | Type | Paramètres |",
              "|---|---|---|---|"]
        for _, f in faults.iterrows():
            L.append(f"| {f['t_start'] - t0:.1f} | {f['t_end'] - t0:.1f} | {f['type']} | {f.get('params', '')} |")
        L.append("")
    L += ["## Incidents (violations du SLO)", ""]
    if not incidents:
        L += ["Aucune fenêtre en violation.", ""]
    for i, inc in enumerate(incidents, 1):
        L += [f"### Incident {i}", "",
              "| | |", "|---|---|",
              f"| Fenêtre de violation | {inc['t_start'] - t0:.0f} s → {inc['t_end'] - t0:.0f} s ({inc['duration_s']:.0f} s) |",
              f"| **Composant responsable** | **{inc['responsible_label']}** — {inc['detail']} |",
              f"| p50 / p95 / p99 | {fmt_s(inc['p50'])} / {fmt_s(inc['p95'])} / {fmt_s(inc['p99'])} (max {fmt_s(inc['max_latency_s'])}) |",
              f"| Perturbation associée | {inc['fault']['type'] if inc['fault'] else 'aucune connue'} |",
              f"| MTTD | {fmt_s(inc['mttd_s'])} |",
              f"| MTTR | {fmt_s(inc['mttr_s'])} (dont {fmt_s(inc['recovery_after_fault_s'])} après la fin de la panne) |",
              f"| Impact utilisateur | {inc['late']} événements en retard, {inc['lost']} perdus sur {inc['events']} ; "
              f"{inc['sensors_affected_pct']:.0f} % des capteurs touchés ; donnée la plus ancienne affichée avec {fmt_s(inc['max_latency_s'])} de retard |",
              f"| Correction proposée | {inc['correction']} |", ""]
    if resources is not None and len(resources):
        L += ["## Ressources consommées", "", "| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |",
              "|---|---|---|---|---|"]
        cpu = cpu_seconds(resources)
        for comp, g in resources.groupby("component"):
            cpu_s = cpu.get(comp, 0.0)
            per_k = 1000 * cpu_s / max(summary["received"], 1)
            L.append(f"| {comp} | {g['cpu_pct'].mean():.1f} % | {g['cpu_pct'].max():.1f} % | "
                     f"{g['rss_mb'].max():.0f} Mo | {per_k:.2f} |")
        L.append("")
    if summary.get("efficiency"):
        write_efficiency(L, summary["efficiency"], slo)
    L += ["## Définitions", "",
          "- **MTTD** : délai entre le début de la perturbation et la détection de la violation "
          "(fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).",
          "- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre "
          "conforme suivant l'incident est jugée (service rétabli et confirmé).",
          "- **Composant responsable** : segment dont la latence moyenne augmente le plus par "
          "rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), "
          "ou Edge si les pertes viennent de l'éviction de la file locale.",
          "- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`."]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def run(args) -> dict:
    slo = load_slo(args.slo)
    thr = float(slo["objective"]["latency_threshold_s"])
    os.makedirs(args.out, exist_ok=True)
    sent = pd.read_csv(args.sent)
    events = pd.read_csv(args.events)
    drops = pd.read_csv(args.drops) if args.drops and os.path.exists(args.drops) else None
    faults = pd.read_csv(args.faults) if args.faults and os.path.exists(args.faults) else None
    downtime = (pd.read_csv(args.edge_downtime)
                if getattr(args, "edge_downtime", None) and os.path.exists(args.edge_downtime)
                else None)
    resources = (pd.read_csv(args.resources)
                 if args.resources and os.path.exists(args.resources) else None)

    df = join_events(sent, events, drops, thr, downtime)
    t0 = float(df["t_gen"].min())
    win = evaluate_windows(df, slo, t0)
    incidents = find_incidents(df, win, faults, slo)

    rec = df[df["received"]]
    tot = rec["total"].values
    n = len(df)
    summary = {
        "name": args.name, "sent": n, "received": int(df["received"].sum()),
        "lost": int((df["status"] == "perdu").sum()),
        "loss_pct": 100.0 * (df["status"] == "perdu").sum() / n,
        "good_pct": 100.0 * (df["status"] == "ok").sum() / n,
        "duplicates_in_cloud": int(events["event_id"].duplicated().sum()),
        "windows": len(win), "violating_windows": int(win["violation"].sum()),
    }
    for q in (50, 95, 99):
        summary[f"p{q}"] = pct(tot, q)
        summary[f"p{q}_ci"] = bootstrap_ci(tot, q)
    obj = slo["objective"]
    summary["respected"] = bool(summary["good_pct"] >= obj["percentile"]
                                and summary["loss_pct"] <= obj["max_loss_pct"])
    mean_total = rec["total"].mean() if len(rec) else 1
    seg_table = [{"segment": s, "label": SEG_LABEL[s], "p50": pct(rec[s].values, 50),
                  "p95": pct(rec[s].values, 95), "p99": pct(rec[s].values, 99),
                  "share": 100.0 * rec[s].mean() / mean_total if len(rec) else 0}
                 for s in SEGMENTS]
    summary["segments"] = seg_table
    summary["incidents"] = incidents

    def opt_csv(attr):
        p = getattr(args, attr, None)
        return pd.read_csv(p) if p and os.path.exists(p) else None
    summary["efficiency"] = compute_efficiency(slo, summary["received"], resources,
                                               opt_csv("network"), opt_csv("energy_measured"))

    df.drop(columns=["window"]).to_csv(os.path.join(args.out, "events_joined.csv"), index=False)
    win.to_csv(os.path.join(args.out, "windows.csv"), index=False)
    make_plots(df, win, incidents, faults, t0, thr, args.out)
    write_report(os.path.join(args.out, "rapport_slo.md"), slo, summary, seg_table,
                 incidents, faults, resources, t0, args.name)
    with open(os.path.join(args.out, "verdict.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False, default=float)
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--events", required=True)
    p.add_argument("--sent", required=True)
    p.add_argument("--faults")
    p.add_argument("--drops")
    p.add_argument("--resources")
    p.add_argument("--network", help="network.csv : compteurs d'octets Edge / WAN")
    p.add_argument("--energy-measured", help="energy_measured.csv : mesure RAPL (Linux)")
    p.add_argument("--edge-downtime", help="edge_downtime.csv écrit par la passerelle")
    p.add_argument("--slo", default="slo/slo.yaml")
    p.add_argument("--out", default="reports/latest")
    p.add_argument("--name", default="test")
    args = p.parse_args()
    s = run(args)
    print(f"[{args.name}] {'SLO RESPECTÉ' if s['respected'] else 'SLO VIOLÉ'} | "
          f"sous seuil {s['good_pct']:.2f} % | pertes {s['loss_pct']:.3f} % | "
          f"p99 {fmt_s(s['p99'])} | incidents {len(s['incidents'])}")
    for inc in s["incidents"]:
        print(f"  - {inc['responsible_label']} : {inc['detail']} | MTTD {fmt_s(inc['mttd_s'])} "
              f"MTTR {fmt_s(inc['mttr_s'])}")
    print(f"  rapport : {os.path.join(args.out, 'rapport_slo.md')}")
    sys.exit(0 if s["respected"] else 2)


if __name__ == "__main__":
    main()
