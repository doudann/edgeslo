# Rapport SLO — cloud_down

**Verdict global : ❌ SLO VIOLÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 9000 | |
| Part visible sous 2 s | 63.70 % | ≥ 99 % |
| Pertes | 0.000 % (0) | < 0.1 % |
| p50 | 16 ms (IC95 16 ms – 16 ms) | |
| p95 | 28.18 s (IC95 27.71 s – 28.53 s) | |
| p99 | 31.47 s (IC95 31.35 s – 31.64 s) | < 2 s |
| Fenêtres en violation | 8 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 0.0 % |
| Réseau local / broker MQTT | 1 ms | 2 ms | 3 ms | 0.0 % |
| Passerelle Edge | 8 ms | 2.12 s | 2.35 s | 7.4 % |
| WAN | 5 ms | 65 ms | 66 ms | 0.4 % |
| Cloud | 0 ms | 27.75 s | 31.32 s | 92.2 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 29.9 | 59.9 | cloud_down | {} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 65 s (40 s) |
| **Composant responsable** | **Cloud** — +12.99 s de latence moyenne sur ce segment par rapport au régime nominal |
| p50 / p95 / p99 | 13.77 s / 30.44 s / 31.97 s (max 32.31 s) |
| Perturbation associée | cloud_down |
| MTTD | 2.07 s |
| MTTR | 42.07 s (dont 12.07 s après la fin de la panne) |
| Impact utilisateur | 3267 événements en retard, 0 perdus sur 4000 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 32.31 s de retard |
| Correction proposée | Redondance du service d'ingestion (2 instances + répartiteur), redémarrage automatique (restart: always / healthcheck) et alerte sur /health. |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 5.3 % | 7.0 % | 40 Mo | 0.59 |
| cloud | 7.0 % | 10.0 % | 54 Mo | 0.29 |
| edge | 8.2 % | 15.0 % | 45 Mo | 0.91 |
| wan | 8.2 % | 16.0 % | 48 Mo | 0.92 |

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
