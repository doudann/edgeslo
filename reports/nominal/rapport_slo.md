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
| p50 | 62 ms (IC95 62 ms – 63 ms) | |
| p95 | 135 ms (IC95 129 ms – 140 ms) | |
| p99 | 341 ms (IC95 317 ms – 373 ms) | < 2 s |
| Fenêtres en violation | 0 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 2.2 % |
| Réseau local / broker MQTT | 2 ms | 15 ms | 220 ms | 11.3 % |
| Passerelle Edge | 31 ms | 75 ms | 124 ms | 47.9 % |
| WAN | 26 ms | 35 ms | 52 ms | 37.0 % |
| Cloud | 1 ms | 2 ms | 4 ms | 1.6 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Incidents (violations du SLO)

Aucune fenêtre en violation.

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 15.5 % | 23.7 % | 50 Mo | 1.89 |
| cloud | 5.9 % | 10.7 % | 67 Mo | 0.71 |
| edge | 14.6 % | 26.1 % | 50 Mo | 1.79 |
| wan | 39.5 % | 59.7 % | 53 Mo | 4.78 |

## Énergie et efficacité réseau

Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif (hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le générateur de charge sont exclus : ce ne sont pas des composants du système.

| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |
|---|---|---|---|---|---|
| edge | broker, edge | 33.1 | 0.9 | 29.8 J | 3.31 |
| cloud | cloud | 6.4 | 2.76 | 17.7 J | 1.96 |
| **Total** | | | | **47.5 J** | **5.27** |

| Réseau WAN (montant) | Valeur |
|---|---|
| Charge utile avant compression | 3.13 Mo |
| Charge utile envoyée | 0.75 Mo (compression × 4.2) |
| Requêtes | 1512 (6.0 événements / requête) |
| Octets WAN / événement | 134 o |
| Référence naïve (1 requête par événement, sans compression) | 648 o |
| **Volume WAN évité** | **79.3 %** |
| Octets comptés par l'émulateur WAN (renvois compris) | 0.75 Mo |

Surcoût par requête modélisé : 300 o (en-têtes HTTP et TCP/IP).

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
