# Rapport SLO — broker_down

**Verdict global : ❌ SLO VIOLÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 8941 | |
| Part visible sous 2 s | 78.58 % | ≥ 99 % |
| Pertes | 0.656 % (59) | < 0.1 % |
| p50 | 72 ms (IC95 71 ms – 73 ms) | |
| p95 | 14.43 s (IC95 14.04 s – 14.73 s) | |
| p99 | 17.52 s (IC95 17.21 s – 17.70 s) | < 2 s |
| Fenêtres en violation | 5 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 0.1 % |
| Réseau local / broker MQTT | 2 ms | 14.33 s | 17.43 s | 96.6 % |
| Passerelle Edge | 36 ms | 104 ms | 132 ms | 1.9 % |
| WAN | 27 ms | 44 ms | 53 ms | 1.4 % |
| Cloud | 1 ms | 5 ms | 6 ms | 0.1 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 28.9 | 43.9 | broker_down | {} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 50 s (25 s) |
| **Composant responsable** | **Réseau local / broker MQTT** — +7.77 s de latence moyenne sur ce segment par rapport au régime nominal |
| p50 / p95 / p99 | 7.66 s / 17.14 s / 18.56 s (max 19.19 s) |
| Perturbation associée | broker_down |
| MTTD | 3.10 s |
| MTTR | 28.10 s (dont 13.09 s après la fin de la panne) |
| Impact utilisateur | 1869 événements en retard, 59 perdus sur 2500 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 19.19 s de retard |
| Correction proposée | Superviser le broker MQTT (redémarrage auto, healthcheck), le doubler (bridge MQTT) et garder la file côté capteur (QoS 1). |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 22.1 % | 75.5 % | 53 Mo | 2.47 |
| cloud | 5.2 % | 14.3 % | 61 Mo | 0.65 |
| edge | 15.2 % | 43.8 % | 51 Mo | 1.85 |
| wan | 32.5 % | 58.4 % | 53 Mo | 3.88 |

## Énergie et efficacité réseau

Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif (hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le générateur de charge sont exclus : ce ne sont pas des composants du système.

| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |
|---|---|---|---|---|---|
| edge | broker, edge | 38.7 | 0.9 | 34.8 J | 3.89 |
| cloud | cloud | 5.8 | 2.76 | 16.0 J | 1.78 |
| **Total** | | | | **50.8 J** | **5.68** |

| Réseau WAN (montant) | Valeur |
|---|---|
| Charge utile avant compression | 3.10 Mo |
| Charge utile envoyée | 0.69 Mo (compression × 4.5) |
| Requêtes | 1215 (7.4 événements / requête) |
| Octets WAN / événement | 118 o |
| Référence naïve (1 requête par événement, sans compression) | 647 o |
| **Volume WAN évité** | **81.8 %** |
| Octets comptés par l'émulateur WAN (renvois compris) | 0.69 Mo |

Surcoût par requête modélisé : 300 o (en-têtes HTTP et TCP/IP).

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
