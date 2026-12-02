# Rapport SLO — nominal_sans_compression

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
| p50 | 64 ms (IC95 63 ms – 64 ms) | |
| p95 | 138 ms (IC95 134 ms – 141 ms) | |
| p99 | 263 ms (IC95 227 ms – 326 ms) | < 2 s |
| Fenêtres en violation | 0 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 2.2 % |
| Réseau local / broker MQTT | 2 ms | 7 ms | 96 ms | 9.6 % |
| Passerelle Edge | 31 ms | 77 ms | 116 ms | 47.3 % |
| WAN | 25 ms | 52 ms | 65 ms | 39.7 % |
| Cloud | 1 ms | 2 ms | 3 ms | 1.3 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Incidents (violations du SLO)

Aucune fenêtre en violation.

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 15.5 % | 25.4 % | 50 Mo | 1.77 |
| cloud | 5.3 % | 11.5 % | 61 Mo | 0.61 |
| edge | 14.0 % | 25.7 % | 50 Mo | 1.61 |
| wan | 41.4 % | 57.9 % | 53 Mo | 4.78 |

## Énergie et efficacité réseau

Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif (hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le générateur de charge sont exclus : ce ne sont pas des composants du système.

| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |
|---|---|---|---|---|---|
| edge | broker, edge | 30.4 | 0.9 | 27.4 J | 3.04 |
| cloud | cloud | 5.5 | 2.76 | 15.2 J | 1.69 |
| **Total** | | | | **42.6 J** | **4.74** |

| Réseau WAN (montant) | Valeur |
|---|---|
| Charge utile avant compression | 3.14 Mo |
| Charge utile envoyée | 3.14 Mo (compression × 1.0) |
| Requêtes | 1541 (5.8 événements / requête) |
| Octets WAN / événement | 400 o |
| Référence naïve (1 requête par événement, sans compression) | 648 o |
| **Volume WAN évité** | **38.3 %** |
| Octets comptés par l'émulateur WAN (renvois compris) | 3.14 Mo |

Surcoût par requête modélisé : 300 o (en-têtes HTTP et TCP/IP).

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
