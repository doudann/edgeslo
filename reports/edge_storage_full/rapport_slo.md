# Rapport SLO — edge_storage_full

**Verdict global : ❌ SLO VIOLÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 6661 | |
| Part visible sous 2 s | 64.34 % | ≥ 99 % |
| Pertes | 25.989 % (2339) | < 0.1 % |
| p50 | 73 ms (IC95 72 ms – 74 ms) | |
| p95 | 6.92 s (IC95 6.55 s – 7.27 s) | |
| p99 | 12.19 s (IC95 9.21 s – 18.60 s) | < 2 s |
| Fenêtres en violation | 8 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 0.2 % |
| Réseau local / broker MQTT | 2 ms | 15 ms | 63 ms | 0.5 % |
| Passerelle Edge | 38 ms | 635 ms | 830 ms | 10.5 % |
| WAN | 28 ms | 6.62 s | 12.18 s | 88.7 % |
| Cloud | 1 ms | 3 ms | 8 ms | 0.1 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 29.0 | 59.6 | wan_down | {} |
| 24.0 | 69.8 | edge_storage_full | {"max_queue": 1000} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 65 s (40 s) |
| **Composant responsable** | **Passerelle Edge** — stockage Edge saturé : 2339 événements évincés de la file |
| p50 / p95 / p99 | 2.40 s / 9.21 s / 29.14 s (max 33.19 s) |
| Perturbation associée | wan_down |
| MTTD | 3.00 s |
| MTTR | 43.00 s (dont 12.36 s après la fin de la panne) |
| Impact utilisateur | 870 événements en retard, 2339 perdus sur 4000 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 33.19 s de retard |
| Correction proposée | Agrandir le stockage local de l'Edge, compresser/agréger les événements non prioritaires pendant les coupures et alerter à 80 % de remplissage. |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 21.8 % | 29.5 % | 50 Mo | 3.23 |
| cloud | 3.8 % | 12.6 % | 61 Mo | 0.59 |
| edge | 19.0 % | 33.9 % | 50 Mo | 2.81 |
| wan | 25.8 % | 55.6 % | 54 Mo | 4.04 |

## Énergie et efficacité réseau

Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif (hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le générateur de charge sont exclus : ce ne sont pas des composants du système.

| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |
|---|---|---|---|---|---|
| edge | broker, edge | 40.2 | 0.9 | 36.2 J | 5.43 |
| cloud | cloud | 3.9 | 2.76 | 10.9 J | 1.63 |
| **Total** | | | | **47.0 J** | **7.06** |

| Réseau WAN (montant) | Valeur |
|---|---|
| Charge utile avant compression | 2.58 Mo |
| Charge utile envoyée | 0.57 Mo (compression × 4.5) |
| Requêtes | 916 (7.3 événements / requête) |
| Octets WAN / événement | 127 o |
| Référence naïve (1 requête par événement, sans compression) | 688 o |
| **Volume WAN évité** | **81.6 %** |
| Octets comptés par l'émulateur WAN (renvois compris) | 0.52 Mo |

Surcoût par requête modélisé : 300 o (en-têtes HTTP et TCP/IP).

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
