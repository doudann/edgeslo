# Rapport SLO — broker_down

**Verdict global : ❌ SLO VIOLÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 9000 | |
| Part visible sous 2 s | 79.38 % | ≥ 99 % |
| Pertes | 0.000 % (0) | < 0.1 % |
| p50 | 14 ms (IC95 14 ms – 14 ms) | |
| p95 | 15.07 s (IC95 14.68 s – 15.47 s) | |
| p99 | 18.40 s (IC95 18.25 s – 18.58 s) | < 2 s |
| Fenêtres en violation | 5 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 0.1 % |
| Réseau local / broker MQTT | 1 ms | 14.73 s | 18.33 s | 93.4 % |
| Passerelle Edge | 6 ms | 881 ms | 1.05 s | 5.7 % |
| WAN | 5 ms | 60 ms | 67 ms | 0.8 % |
| Cloud | 0 ms | 1 ms | 2 ms | 0.0 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 29.9 | 44.9 | broker_down | {} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 50 s (25 s) |
| **Composant responsable** | **Réseau local / broker MQTT** — +7.47 s de latence moyenne sur ce segment par rapport au régime nominal |
| p50 / p95 / p99 | 7.61 s / 18.05 s / 18.95 s (max 19.19 s) |
| Perturbation associée | broker_down |
| MTTD | 2.12 s |
| MTTR | 27.12 s (dont 12.12 s après la fin de la panne) |
| Impact utilisateur | 1856 événements en retard, 0 perdus sur 2500 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 19.19 s de retard |
| Correction proposée | Superviser le broker MQTT (redémarrage auto, healthcheck), le doubler (bridge MQTT) et garder la file côté capteur (QoS 1). |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 5.0 % | 32.0 % | 43 Mo | 0.29 |
| cloud | 5.4 % | 9.0 % | 55 Mo | 0.60 |
| edge | 8.5 % | 21.0 % | 44 Mo | 0.95 |
| wan | 8.9 % | 15.0 % | 47 Mo | 1.00 |

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
