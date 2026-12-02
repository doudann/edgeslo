# Rapport SLO — wan_degrade

**Verdict global : ✅ SLO RESPECTÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 9000 | |
| Part visible sous 2 s | 100.00 % | ≥ 99 % |
| Pertes | 0.000 % (0) | < 0.1 % |
| p50 | 15 ms (IC95 15 ms – 15 ms) | |
| p95 | 181 ms (IC95 179 ms – 186 ms) | |
| p99 | 367 ms (IC95 355 ms – 374 ms) | < 2 s |
| Fenêtres en violation | 0 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 2.6 % |
| Réseau local / broker MQTT | 1 ms | 2 ms | 3 ms | 1.6 % |
| Passerelle Edge | 7 ms | 110 ms | 251 ms | 47.7 % |
| WAN | 5 ms | 68 ms | 262 ms | 47.5 % |
| Cloud | 0 ms | 1 ms | 1 ms | 0.6 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 29.9 | 60.0 | wan_delay_loss | {"delay_ms": 100, "loss_pct": 1} |

## Incidents (violations du SLO)

Aucune fenêtre en violation.

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 4.8 % | 7.0 % | 40 Mo | 0.54 |
| cloud | 5.4 % | 10.0 % | 55 Mo | 0.60 |
| edge | 8.5 % | 15.0 % | 43 Mo | 0.95 |
| wan | 9.2 % | 16.0 % | 47 Mo | 1.03 |

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
