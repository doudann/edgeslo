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
| p50 | 81 ms (IC95 79 ms – 83 ms) | |
| p95 | 302 ms (IC95 296 ms – 308 ms) | |
| p99 | 461 ms (IC95 429 ms – 482 ms) | < 2 s |
| Fenêtres en violation | 0 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 1.3 % |
| Réseau local / broker MQTT | 2 ms | 8 ms | 55 ms | 3.4 % |
| Passerelle Edge | 41 ms | 183 ms | 300 ms | 51.3 % |
| WAN | 30 ms | 114 ms | 126 ms | 42.9 % |
| Cloud | 1 ms | 3 ms | 5 ms | 1.1 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 28.9 | 59.7 | wan_delay_loss | {"delay_ms": 100, "loss_pct": 1} |

## Incidents (violations du SLO)

Aucune fenêtre en violation.

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 21.3 % | 30.3 % | 50 Mo | 2.45 |
| cloud | 4.9 % | 14.6 % | 61 Mo | 0.58 |
| edge | 14.1 % | 22.9 % | 50 Mo | 1.64 |
| wan | 32.9 % | 59.7 % | 53 Mo | 3.86 |

## Énergie et efficacité réseau

Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif (hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le générateur de charge sont exclus : ce ne sont pas des composants du système.

| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |
|---|---|---|---|---|---|
| edge | broker, edge | 36.8 | 0.9 | 33.1 J | 3.68 |
| cloud | cloud | 5.2 | 2.76 | 14.3 J | 1.59 |
| **Total** | | | | **47.4 J** | **5.27** |

| Réseau WAN (montant) | Valeur |
|---|---|
| Charge utile avant compression | 3.12 Mo |
| Charge utile envoyée | 0.68 Mo (compression × 4.6) |
| Requêtes | 1179 (7.6 événements / requête) |
| Octets WAN / événement | 115 o |
| Référence naïve (1 requête par événement, sans compression) | 647 o |
| **Volume WAN évité** | **82.2 %** |
| Octets comptés par l'émulateur WAN (renvois compris) | 0.68 Mo |

Surcoût par requête modélisé : 300 o (en-têtes HTTP et TCP/IP).

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
