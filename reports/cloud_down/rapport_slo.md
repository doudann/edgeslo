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
| Part visible sous 2 s | 57.11 % | ≥ 99 % |
| Pertes | 0.000 % (0) | < 0.1 % |
| p50 | 115 ms (IC95 110 ms – 123 ms) | |
| p95 | 31.80 s (IC95 31.50 s – 32.17 s) | |
| p99 | 35.03 s (IC95 34.82 s – 35.11 s) | < 2 s |
| Fenêtres en violation | 9 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 0.0 % |
| Réseau local / broker MQTT | 2 ms | 11 ms | 84 ms | 0.1 % |
| Passerelle Edge | 65 ms | 5.00 s | 5.57 s | 18.6 % |
| WAN | 31 ms | 55 ms | 1.21 s | 0.6 % |
| Cloud | 2 ms | 30.02 s | 33.68 s | 80.7 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 28.9 | 58.9 | cloud_down | {} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 70 s (45 s) |
| **Composant responsable** | **Cloud** — +13.27 s de latence moyenne sur ce segment par rapport au régime nominal |
| p50 / p95 / p99 | 16.19 s / 33.91 s / 35.42 s (max 35.87 s) |
| Perturbation associée | cloud_down |
| MTTD | 3.14 s |
| MTTR | 48.14 s (dont 18.07 s après la fin de la panne) |
| Impact utilisateur | 3860 événements en retard, 0 perdus sur 4499 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 35.87 s de retard |
| Correction proposée | Redondance du service d'ingestion (2 instances + répartiteur), redémarrage automatique (restart: always / healthcheck) et alerte sur /health. |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 19.4 % | 27.9 % | 50 Mo | 2.32 |
| cloud | 6.3 % | 45.8 % | 60 Mo | 0.80 |
| edge | 14.2 % | 35.5 % | 51 Mo | 1.72 |
| wan | 23.3 % | 66.0 % | 53 Mo | 2.98 |

## Énergie et efficacité réseau

Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif (hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le générateur de charge sont exclus : ce ne sont pas des composants du système.

| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |
|---|---|---|---|---|---|
| edge | broker, edge | 36.3 | 0.9 | 32.7 J | 3.63 |
| cloud | cloud | 7.2 | 2.76 | 19.8 J | 2.20 |
| **Total** | | | | **52.5 J** | **5.84** |

| Réseau WAN (montant) | Valeur |
|---|---|
| Charge utile avant compression | 3.51 Mo |
| Charge utile envoyée | 0.71 Mo (compression × 5.0) |
| Requêtes | 848 (10.6 événements / requête) |
| Octets WAN / événement | 107 o |
| Référence naïve (1 requête par événement, sans compression) | 690 o |
| **Volume WAN évité** | **84.5 %** |
| Octets comptés par l'émulateur WAN (renvois compris) | 0.71 Mo |

Surcoût par requête modélisé : 300 o (en-têtes HTTP et TCP/IP).

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
