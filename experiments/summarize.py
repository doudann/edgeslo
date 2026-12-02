"""Régénère reports/README.md à partir des verdict.json de chaque scénario.

  python experiments/summarize.py            # après run_local.py --all
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from edgeslo.slo_check import fmt_s  # noqa: E402

FAULT_LABEL = {
    "nominal": "aucune",
    "nominal_sans_compression": "aucune, lots non compressés",
    "wan_degrade": "WAN +100 ms, 1 % pertes (30 s)",
    "wan_cut": "coupure WAN 30 s",
    "cloud_down": "Cloud arrêté 30 s",
    "broker_down": "broker MQTT arrêté 15 s",
    "edge_storage_full": "file Edge limitée à 1000 + coupure WAN 30 s",
    "edge_restart": "passerelle Edge tuée 10 s",
}


def main(reports: Path = ROOT / "reports") -> None:
    conf = yaml.safe_load(open(ROOT / "experiments/scenarios.yaml", encoding="utf-8"))
    d = conf["defaults"]
    rows, eff_rows = [], []
    for name in conf["scenarios"]:
        f = reports / name / "verdict.json"
        if not f.exists():
            continue
        s = json.loads(f.read_text(encoding="utf-8"))
        inc = s["incidents"][0] if s["incidents"] else None
        rows.append(
            f"| [{name}]({name}/rapport_slo.md) | {FAULT_LABEL.get(name, '')} | "
            f"{'✅ respecté' if s['respected'] else '❌ violé'} | {s['good_pct']:.1f} % | "
            f"{s['loss_pct']:.2f} % | {fmt_s(s['p50'])} | {fmt_s(s['p95'])} | {fmt_s(s['p99'])} | "
            f"{inc['responsible_label'] if inc else '–'} | "
            f"{fmt_s(inc['mttd_s']) if inc else '–'} | {fmt_s(inc['mttr_s']) if inc else '–'} |")
        e = s.get("efficiency") or {}
        en, net = e.get("energy", {}), e.get("network", {})
        if en or net:
            nodes = en.get("nodes", {})
            eff_rows.append(
                f"| {name} | {nodes.get('edge', {}).get('j_per_1000_events', 0):.2f} | "
                f"{nodes.get('cloud', {}).get('j_per_1000_events', 0):.2f} | "
                f"{en.get('j_per_1000_events', 0):.2f} | "
                f"{net.get('wan_bytes_per_event', 0):.0f} o | "
                f"× {net.get('compression_ratio') or 1:.1f} | "
                f"{net.get('wan_volume_avoided_pct', 0):.1f} % |")
    L = ["# Résultats d'exécution (exécution locale de référence)", "",
         f"{d['clients']} capteurs × {d['rate']} ev/s, {d['duration']} s par scénario "
         f"({d['clients'] * d['rate'] * d['duration']} événements), WAN {d['wan_rate_kbps'] / 1000:g} Mbit/s. "
         "SLO : 99 % des événements visibles en moins de 2 s, pertes < 0,1 %. "
         "Machine : voir `docs/architecture.md`, section 5.", "",
         "| Scénario | Perturbation | Verdict | < 2 s | Pertes | p50 | p95 | p99 | Responsable attribué | MTTD | MTTR |",
         "|---|---|---|---|---|---|---|---|---|---|---|", *rows, ""]
    if eff_rows:
        L += ["## Énergie et efficacité réseau", "",
              "Énergie estimée (CPU-s × W par cœur, hypothèses dans `slo/slo.yaml`), en joules "
              "pour 1000 événements livrés. Volume WAN évité : par rapport à une requête par "
              "événement sans compression.", "",
              "| Scénario | Edge J/1000 | Cloud J/1000 | Total J/1000 | Octets WAN / événement | Compression | Volume WAN évité |",
              "|---|---|---|---|---|---|---|", *eff_rows, ""]
    a, b = (reports / n / "verdict.json" for n in ("nominal", "nominal_sans_compression"))
    if a.exists() and b.exists():
        va, vb = (json.loads(p.read_text(encoding="utf-8")) for p in (a, b))
        na, nb = va["efficiency"]["network"], vb["efficiency"]["network"]
        ea, eb = va["efficiency"]["energy"], vb["efficiency"]["energy"]
        L += ["### Lecture : effet de la compression (nominal vs nominal_sans_compression)", "",
              f"- Octets WAN par événement : {nb['wan_bytes_per_event']:.0f} o → "
              f"{na['wan_bytes_per_event']:.0f} o "
              f"(**−{100 * (1 - na['wan_bytes_per_event'] / nb['wan_bytes_per_event']):.0f} %**).",
              f"- Énergie CPU estimée : {eb['j_per_1000_events']:.2f} → {ea['j_per_1000_events']:.2f} "
              f"J / 1000 événements ({100 * (ea['j_per_1000_events'] / eb['j_per_1000_events'] - 1):+.0f} %) : "
              "compresser coûte du CPU sur l'Edge. Le compromis est favorable quand le WAN est "
              "lent, facturé au volume ou coûteux en énergie (radio cellulaire, satellite).",
              f"- p99 : {fmt_s(vb['p99'])} → {fmt_s(va['p99'])}, très loin du seuil de 2 s dans les deux cas.",
              "- Une seule exécution par scénario, sur une machine partagée par l'Edge et le Cloud : "
              "les écarts de quelques % (énergie) ou de quelques dizaines de ms (p99) sont dans le "
              "bruit de mesure. Répéter les essais avant de conclure finement.",
              "- Pertes de `broker_down` et `edge_restart` : le broker de test local (amqtt) ne "
              "garde pas les messages en vol quand il est tué ; mosquitto avec persistance (version "
              "Docker / VM) est prévu pour corriger cela, à vérifier sur les VM.", ""]
    L += ["Chaque dossier contient : `rapport_slo.md` (rapport généré), `verdict.json`, "
          "`events_joined.csv` (données brutes, un événement par ligne avec tous ses horodatages), "
          "`windows.csv`, `data/` (envois, export Cloud, pannes, ressources, compteurs réseau), "
          "`logs/`, et les graphiques `latence_timeline.png`, `segments.png`, `cdf.png`.", "",
          "Reproduire : `python experiments/run_local.py --all` puis `python experiments/summarize.py`."]
    (reports / "README.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    print(f"{reports / 'README.md'} : {len(rows)} scénarios")


if __name__ == "__main__":
    main()
