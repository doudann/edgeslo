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
| Part visible sous 2 s | 59.21 % | ≥ 99 % |
| Pertes | 0.000 % (0) | < 0.1 % |
| p50 | 94 ms (IC95 91 ms – 97 ms) | |
| p95 | 29.89 s (IC95 29.59 s – 30.10 s) | |
| p99 | 32.80 s (IC95 32.70 s – 32.86 s) | < 2 s |
| Fenêtres en violation | 9 / 18 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 0.0 % |
| Réseau local / broker MQTT | 2 ms | 12 ms | 89 ms | 0.1 % |
| Passerelle Edge | 54 ms | 4.79 s | 5.08 s | 17.0 % |
| WAN | 31 ms | 28.82 s | 32.48 s | 82.9 % |
| Cloud | 2 ms | 5 ms | 9 ms | 0.0 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 28.8 | 59.2 | wan_down | {} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 70 s (45 s) |
| **Composant responsable** | **WAN** — +12.36 s de latence moyenne sur ce segment par rapport au régime nominal |
| p50 / p95 / p99 | 14.68 s / 31.69 s / 33.17 s (max 33.64 s) |
| Perturbation associée | wan_down |
| MTTD | 3.24 s |
| MTTR | 48.24 s (dont 17.79 s après la fin de la panne) |
| Impact utilisateur | 3671 événements en retard, 0 perdus sur 4500 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 33.64 s de retard |
| Correction proposée | Compresser et regrouper les lots, prioriser les alertes, réduire le timeout et la reprise exponentielle ; envisager un lien de secours (4G). |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 16.1 % | 26.7 % | 51 Mo | 1.84 |
| cloud | 4.3 % | 15.9 % | 58 Mo | 0.54 |
| edge | 12.7 % | 25.3 % | 52 Mo | 1.49 |
| wan | 23.3 % | 59.0 % | 54 Mo | 2.84 |

## Énergie et efficacité réseau

Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif (hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le générateur de charge sont exclus : ce ne sont pas des composants du système.

| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |
|---|---|---|---|---|---|
| edge | broker, edge | 30.0 | 0.9 | 27.0 J | 3.00 |
| cloud | cloud | 4.9 | 2.76 | 13.4 J | 1.49 |
| **Total** | | | | **40.4 J** | **4.49** |

| Réseau WAN (montant) | Valeur |
|---|---|
| Charge utile avant compression | 3.43 Mo |
| Charge utile envoyée | 0.71 Mo (compression × 4.8) |
| Requêtes | 946 (9.5 événements / requête) |
| Octets WAN / événement | 111 o |
| Référence naïve (1 requête par événement, sans compression) | 681 o |
| **Volume WAN évité** | **83.7 %** |
| Octets comptés par l'émulateur WAN (renvois compris) | 0.67 Mo |

Surcoût par requête modélisé : 300 o (en-têtes HTTP et TCP/IP).

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
