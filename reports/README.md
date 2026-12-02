# Résultats d'exécution (exécution locale de référence)

100 capteurs × 1 ev/s, 90 s par scénario (9 000 événements), WAN 5 Mbit/s. SLO : 99 % des événements visibles en moins de 2 s, pertes < 0,1 %.

| Scénario | Perturbation | Verdict | < 2 s | Pertes | p50 | p95 | p99 | Responsable attribué | MTTD | MTTR |
|---|---|---|---|---|---|---|---|---|---|---|
| [nominal](nominal/rapport_slo.md) | aucune | ✅ respecté | 100.0 % | 0.00 % | 13 ms | 19 ms | 23 ms | – | – | – |
| [wan_degrade](wan_degrade/rapport_slo.md) | WAN +100 ms, 1 % pertes (30 s) | ✅ respecté | 100.0 % | 0.00 % | 15 ms | 181 ms | 367 ms | – | – | – |
| [wan_cut](wan_cut/rapport_slo.md) | coupure WAN 30 s | ❌ violé | 62.7 % | 0.00 % | 16 ms | 29.0 s | 32.4 s | WAN | 2.1 s | 42.1 s |
| [cloud_down](cloud_down/rapport_slo.md) | Cloud arrêté 30 s | ❌ violé | 63.7 % | 0.00 % | 16 ms | 28.2 s | 31.5 s | Cloud | 2.1 s | 42.1 s |
| [broker_down](broker_down/rapport_slo.md) | broker MQTT arrêté 15 s | ❌ violé | 79.4 % | 0.00 % | 14 ms | 15.1 s | 18.4 s | Réseau local / broker MQTT | 2.1 s | 27.1 s |
| [edge_storage_full](edge_storage_full/rapport_slo.md) | file Edge limitée à 1000 + coupure WAN 30 s | ❌ violé | 64.7 % | 25.78 % | 13 ms | 7.0 s | 9.4 s | Passerelle Edge | 2.1 s | 42.1 s |
| [edge_restart](edge_restart/rapport_slo.md) | passerelle Edge tuée 10 s | ❌ violé | 88.6 % | 11.39 % | 12 ms | 18 ms | 21 ms | Passerelle Edge | 2.1 s | 22.1 s |

Chaque dossier contient : `rapport_slo.md` (rapport généré), `verdict.json`, `events_joined.csv` (données brutes, un événement par ligne avec tous ses horodatages), `windows.csv`, `data/` (envois, export Cloud, pannes, ressources), `logs/`, et les graphiques `latence_timeline.png`, `segments.png`, `cdf.png`.

Reproduire : `python experiments/run_local.py --all`.
