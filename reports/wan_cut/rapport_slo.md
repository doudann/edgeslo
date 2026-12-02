# Rapport SLO — wan_cut

**Verdict global : ❌ SLO VIOLÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 9000 | |
| Part visible sous 2 s | 62.71 % | ≥ 99 % |
| Pertes | 0.000 % (0) | < 0.1 % |
| p50 | 16 ms (IC95 16 ms – 16 ms) | |
| p95 | 29.04 s (IC95 28.64 s – 29.45 s) | |
| p99 | 32.43 s (IC95 32.25 s – 32.55 s) | < 2 s |
| Fenêtres en violation | 8 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 0.0 % |
| Réseau local / broker MQTT | 1 ms | 2 ms | 3 ms | 0.0 % |
| Passerelle Edge | 8 ms | 2.16 s | 2.38 s | 7.2 % |
| WAN | 5 ms | 28.68 s | 32.33 s | 92.7 % |
| Cloud | 0 ms | 1 ms | 2 ms | 0.0 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 29.9 | 59.9 | wan_down | {} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 65 s (40 s) |
| **Composant responsable** | **WAN** — +13.78 s de latence moyenne sur ce segment par rapport au régime nominal |
| p50 / p95 / p99 | 14.68 s / 31.44 s / 32.87 s (max 33.29 s) |
| Perturbation associée | wan_down |
| MTTD | 2.08 s |
| MTTR | 42.08 s (dont 12.06 s après la fin de la panne) |
| Impact utilisateur | 3356 événements en retard, 0 perdus sur 4000 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 33.29 s de retard |
| Correction proposée | Compresser et regrouper les lots, prioriser les alertes, réduire le timeout et la reprise exponentielle ; envisager un lien de secours (4G). |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 5.2 % | 7.0 % | 40 Mo | 0.57 |
| cloud | 5.0 % | 12.0 % | 55 Mo | 0.55 |
| edge | 8.2 % | 16.0 % | 45 Mo | 0.90 |
| wan | 8.4 % | 17.0 % | 48 Mo | 0.93 |

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
