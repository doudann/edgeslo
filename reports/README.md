# Résultats d'exécution (exécution locale de référence)

100 capteurs × 1 ev/s, 90 s par scénario (9000 événements), WAN 5 Mbit/s. SLO : 99 % des événements visibles en moins de 2 s, pertes < 0,1 %. Machine : voir `docs/architecture.md`, section 5.

| Scénario | Perturbation | Verdict | < 2 s | Pertes | p50 | p95 | p99 | Responsable attribué | MTTD | MTTR |
|---|---|---|---|---|---|---|---|---|---|---|
| [nominal](nominal/rapport_slo.md) | aucune | ✅ respecté | 100.0 % | 0.00 % | 62 ms | 135 ms | 341 ms | – | – | – |
| [nominal_sans_compression](nominal_sans_compression/rapport_slo.md) | aucune, lots non compressés | ✅ respecté | 100.0 % | 0.00 % | 64 ms | 138 ms | 263 ms | – | – | – |
| [wan_degrade](wan_degrade/rapport_slo.md) | WAN +100 ms, 1 % pertes (30 s) | ✅ respecté | 100.0 % | 0.00 % | 81 ms | 302 ms | 461 ms | – | – | – |
| [wan_cut](wan_cut/rapport_slo.md) | coupure WAN 30 s | ❌ violé | 59.2 % | 0.00 % | 94 ms | 29.89 s | 32.80 s | WAN | 3.24 s | 48.24 s |
| [cloud_down](cloud_down/rapport_slo.md) | Cloud arrêté 30 s | ❌ violé | 57.1 % | 0.00 % | 115 ms | 31.80 s | 35.03 s | Cloud | 3.14 s | 48.14 s |
| [broker_down](broker_down/rapport_slo.md) | broker MQTT arrêté 15 s | ❌ violé | 78.6 % | 0.66 % | 72 ms | 14.43 s | 17.52 s | Réseau local / broker MQTT | 3.10 s | 28.10 s |
| [edge_storage_full](edge_storage_full/rapport_slo.md) | file Edge limitée à 1000 + coupure WAN 30 s | ❌ violé | 64.3 % | 25.99 % | 73 ms | 6.92 s | 12.19 s | Passerelle Edge | 3.00 s | 43.00 s |
| [edge_restart](edge_restart/rapport_slo.md) | passerelle Edge tuée 10 s | ❌ violé | 85.6 % | 14.32 % | 62 ms | 115 ms | 181 ms | Passerelle Edge | 3.28 s | 23.28 s |

## Énergie et efficacité réseau

Énergie estimée (CPU-s × W par cœur, hypothèses dans `slo/slo.yaml`), en joules pour 1000 événements livrés. Volume WAN évité : par rapport à une requête par événement sans compression.

| Scénario | Edge J/1000 | Cloud J/1000 | Total J/1000 | Octets WAN / événement | Compression | Volume WAN évité |
|---|---|---|---|---|---|---|
| nominal | 3.31 | 1.96 | 5.27 | 134 o | × 4.2 | 79.3 % |
| nominal_sans_compression | 3.04 | 1.69 | 4.74 | 400 o | × 1.0 | 38.3 % |
| wan_degrade | 3.68 | 1.59 | 5.27 | 115 o | × 4.6 | 82.2 % |
| wan_cut | 3.00 | 1.49 | 4.49 | 111 o | × 4.8 | 83.7 % |
| cloud_down | 3.63 | 2.20 | 5.84 | 107 o | × 5.0 | 84.5 % |
| broker_down | 3.89 | 1.78 | 5.68 | 118 o | × 4.5 | 81.8 % |
| edge_storage_full | 5.43 | 1.63 | 7.06 | 127 o | × 4.5 | 81.6 % |
| edge_restart | 3.34 | 2.01 | 5.35 | 134 o | × 4.1 | 79.0 % |

### Lecture : effet de la compression (nominal vs nominal_sans_compression)

- Octets WAN par événement : 400 o → 134 o (**−67 %**).
- Énergie CPU estimée : 4.74 → 5.27 J / 1000 événements (+11 %) : compresser coûte du CPU sur l'Edge. Le compromis est favorable quand le WAN est lent, facturé au volume ou coûteux en énergie (radio cellulaire, satellite).
- p99 : 263 ms → 341 ms, très loin du seuil de 2 s dans les deux cas.
- Une seule exécution par scénario, sur une machine partagée par l'Edge et le Cloud : les écarts de quelques % (énergie) ou de quelques dizaines de ms (p99) sont dans le bruit de mesure. Répéter les essais avant de conclure finement.
- Pertes de `broker_down` et `edge_restart` : le broker de test local (amqtt) ne garde pas les messages en vol quand il est tué ; mosquitto avec persistance (version Docker / VM) est prévu pour corriger cela, à vérifier sur les VM.

Chaque dossier contient : `rapport_slo.md` (rapport généré), `verdict.json`, `events_joined.csv` (données brutes, un événement par ligne avec tous ses horodatages), `windows.csv`, `data/` (envois, export Cloud, pannes, ressources, compteurs réseau), `logs/`, et les graphiques `latence_timeline.png`, `segments.png`, `cdf.png`.

Reproduire : `python experiments/run_local.py --all` puis `python experiments/summarize.py`.
