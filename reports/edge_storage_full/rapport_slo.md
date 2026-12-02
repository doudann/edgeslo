# Rapport SLO — edge_storage_full

**Verdict global : ❌ SLO VIOLÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 6680 | |
| Part visible sous 2 s | 64.66 % | ≥ 99 % |
| Pertes | 25.778 % (2320) | < 0.1 % |
| p50 | 13 ms (IC95 13 ms – 13 ms) | |
| p95 | 6.97 s (IC95 6.60 s – 7.29 s) | |
| p99 | 9.36 s (IC95 9.23 s – 13.65 s) | < 2 s |
| Fenêtres en violation | 8 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 0.2 % |
| Réseau local / broker MQTT | 1 ms | 2 ms | 4 ms | 0.1 % |
| Passerelle Edge | 5 ms | 452 ms | 670 ms | 6.2 % |
| WAN | 5 ms | 6.76 s | 9.35 s | 93.4 % |
| Cloud | 0 ms | 1 ms | 1 ms | 0.0 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 29.9 | 59.9 | wan_down | {} |
| 24.9 | 70.0 | edge_storage_full | {"max_queue": 1000} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 65 s (40 s) |
| **Composant responsable** | **Passerelle Edge** — stockage Edge saturé : 2327 événements évincés de la file |
| p50 / p95 / p99 | 2.26 s / 9.24 s / 27.63 s (max 33.17 s) |
| Perturbation associée | wan_down |
| MTTD | 2.07 s |
| MTTR | 42.07 s (dont 12.05 s après la fin de la panne) |
| Impact utilisateur | 861 événements en retard, 2320 perdus sur 3999 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 33.17 s de retard |
| Correction proposée | Agrandir le stockage local de l'Edge, compresser/agréger les événements non prioritaires pendant les coupures et alerter à 80 % de remplissage. |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 4.8 % | 7.0 % | 40 Mo | 0.73 |
| cloud | 4.6 % | 9.0 % | 54 Mo | 0.69 |
| edge | 7.6 % | 14.0 % | 43 Mo | 1.15 |
| wan | 7.8 % | 16.0 % | 47 Mo | 1.18 |

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
