# Rapport SLO — edge_restart

**Verdict global : ❌ SLO VIOLÉ**

## SLO évalué

> Sous 100 clients et un WAN à 5 Mbit/s, 99 % des événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0.1 % de pertes.

Fenêtre d'évaluation : 5 s.

## Résultat global

| Indicateur | Valeur | Objectif |
|---|---|---|
| Événements envoyés | 9000 | |
| Reçus par le Cloud | 7711 | |
| Part visible sous 2 s | 85.58 % | ≥ 99 % |
| Pertes | 14.322 % (1289) | < 0.1 % |
| p50 | 62 ms (IC95 61 ms – 62 ms) | |
| p95 | 115 ms (IC95 110 ms – 118 ms) | |
| p99 | 181 ms (IC95 172 ms – 189 ms) | < 2 s |
| Fenêtres en violation | 4 / 19 | 0 |

## Décomposition par segment (événements reçus)

| Segment | p50 | p95 | p99 | Part moyenne |
|---|---|---|---|---|
| Capteur | 2 ms | 3 ms | 3 ms | 2.0 % |
| Réseau local / broker MQTT | 2 ms | 8 ms | 55 ms | 5.0 % |
| Passerelle Edge | 30 ms | 67 ms | 107 ms | 58.8 % |
| WAN | 26 ms | 33 ms | 50 ms | 32.9 % |
| Cloud | 1 ms | 2 ms | 3 ms | 1.3 % |

![latence](latence_timeline.png)

![segments](segments.png)

## Perturbations injectées

| Début (s) | Fin (s) | Type | Paramètres |
|---|---|---|---|
| 28.7 | 38.7 | edge_restart | {} |

## Incidents (violations du SLO)

### Incident 1

| | |
|---|---|
| Fenêtre de violation | 25 s → 45 s (20 s) |
| **Composant responsable** | **Passerelle Edge** — passerelle Edge arrêtée : 1289 événements publiés pendant l'arrêt n'ont pas été conservés par le broker |
| p50 / p95 / p99 | 64 ms / 117 ms / 12.95 s (max 13.01 s) |
| Perturbation associée | edge_restart |
| MTTD | 3.28 s |
| MTTR | 23.28 s (dont 13.28 s après la fin de la panne) |
| Impact utilisateur | 9 événements en retard, 1289 perdus sur 1999 ; 100 % des capteurs touchés ; donnée la plus ancienne affichée avec 13.01 s de retard |
| Correction proposée | Utiliser un broker à sessions persistantes (mosquitto `persistence true`, passerelle en `clean_session=False`) pour que les messages attendent la passerelle ; redémarrage automatique en moins de 5 s ; passerelle de secours. |

## Ressources consommées

| Composant | CPU moyen | CPU max | Mémoire max (RSS) | CPU-s / 1000 événements |
|---|---|---|---|---|
| broker | 12.1 % | 22.1 % | 50 Mo | 1.73 |
| cloud | 5.3 % | 13.1 % | 63 Mo | 0.73 |
| edge | 13.1 % | 31.7 % | 50 Mo | 1.98 |
| wan | 33.9 % | 56.1 % | 53 Mo | 4.78 |

## Énergie et efficacité réseau

Énergie **estimée** = CPU-s du composant × puissance dynamique par cœur actif (hypothèses dans `slo/slo.yaml`, section `energy`). L'émulateur WAN et le générateur de charge sont exclus : ce ne sont pas des composants du système.

| Nœud | Composants | CPU-s | W / cœur | Énergie | J / 1000 événements |
|---|---|---|---|---|---|
| edge | broker, edge | 28.6 | 0.9 | 25.7 J | 3.34 |
| cloud | cloud | 5.6 | 2.76 | 15.5 J | 2.01 |
| **Total** | | | | **41.3 J** | **5.35** |

| Réseau WAN (montant) | Valeur |
|---|---|
| Charge utile avant compression | 2.63 Mo |
| Charge utile envoyée | 0.64 Mo (compression × 4.1) |
| Requêtes | 1319 (5.8 événements / requête) |
| Octets WAN / événement | 134 o |
| Référence naïve (1 requête par événement, sans compression) | 641 o |
| **Volume WAN évité** | **79.0 %** |
| Octets comptés par l'émulateur WAN (renvois compris) | 0.66 Mo |

Surcoût par requête modélisé : 300 o (en-têtes HTTP et TCP/IP).

## Définitions

- **MTTD** : délai entre le début de la perturbation et la détection de la violation (fin de la 1re fenêtre en violation + seuil de latence : c'est l'instant où la fenêtre peut être jugée).
- **MTTR** : délai entre le début de la perturbation et l'instant où la 1re fenêtre conforme suivant l'incident est jugée (service rétabli et confirmé).
- **Composant responsable** : segment dont la latence moyenne augmente le plus par rapport au régime nominal (temps de renvoi rattaché à la cause mesurée par l'Edge), ou Edge si les pertes viennent de l'éviction de la file locale.
- Données brutes : `events_joined.csv` (un événement par ligne), `windows.csv`.
