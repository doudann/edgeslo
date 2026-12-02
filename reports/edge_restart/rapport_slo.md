# Rapport SLO — edge_restart

**Verdict global : ❌ SLO VIOLÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 7975 | |
| Part visible sous 2 s | 88.61 % | ≥ 99 % |
| Pertes | 11.389 % (1025) | < 0.1 % |
| p50 | 12 ms (IC95 12 ms – 12 ms) | |
| p95 | 18 ms (IC95 18 ms – 18 ms) | |
| p99 | 21 ms (IC95 20 ms – 21 ms) | < 2 s |
| Fenêtres en violation | 4 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 12.4 % |
| Réseau local / broker MQTT | 1 ms | 2 ms | 3 ms | 7.9 % |
| Passerelle Edge | 5 ms | 10 ms | 11 ms | 41.0 % |
| WAN | 4 ms | 6 ms | 7 ms | 36.4 % |
| Cloud | 0 ms | 0 ms | 1 ms | 2.3 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 29.9 | 39.9 | edge_restart | {} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 45 s (20 s) |
| **Composant responsable** | **Passerelle Edge** — passerelle Edge arrêtée : 1025 événements publiés pendant l'arrêt n'ont pas été conservés par le broker |
| p50 / p95 / p99 | 12 ms / 18 ms / 22 ms (max 28 ms) |
| Perturbation associée | edge_restart |
| MTTD | 2.06 s |
| MTTR | 22.06 s (dont 12.06 s après la fin de la panne) |
| Impact utilisateur | 0 événements en retard, 1025 perdus sur 2000 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 28 ms de retard |
| Correction proposée | Utiliser un broker à sessions persistantes (mosquitto `persistence true`, passerelle en `clean_session=False`) pour que les messages attendent la passerelle ; redémarrage automatique en moins de 5 s ; passerelle de secours. |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 4.9 % | 7.0 % | 40 Mo | 0.61 |
| cloud | 7.0 % | 10.0 % | 54 Mo | 0.87 |
| edge | 10.9 % | 14.0 % | 43 Mo | 0.80 |
| wan | 12.0 % | 17.0 % | 47 Mo | 1.49 |

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
