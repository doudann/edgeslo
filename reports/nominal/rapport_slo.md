# Rapport SLO — nominal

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
| p50 | 13 ms (IC95 13 ms – 13 ms) | |
| p95 | 19 ms (IC95 18 ms – 19 ms) | |
| p99 | 23 ms (IC95 22 ms – 24 ms) | < 2 s |
| Fenêtres en violation | 0 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 12.0 % |
| Réseau local / broker MQTT | 1 ms | 2 ms | 3 ms | 8.0 % |
| Passerelle Edge | 5 ms | 10 ms | 12 ms | 40.0 % |
| WAN | 5 ms | 6 ms | 7 ms | 37.6 % |
| Cloud | 0 ms | 0 ms | 1 ms | 2.4 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Incidents (violations du SLO)

Aucune fenêtre en violation.

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 5.2 % | 7.0 % | 40 Mo | 0.57 |
| cloud | 7.8 % | 11.0 % | 55 Mo | 0.87 |
| edge | 11.2 % | 15.0 % | 43 Mo | 1.25 |
| wan | 13.3 % | 17.0 % | 47 Mo | 1.48 |

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
