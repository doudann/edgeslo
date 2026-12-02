# Architecture, modèle de menace et protocole — EdgeSLO

## 1. Composants

| Composant | Où | Rôle | Instrumentation |
|---|---|---|---|
| Générateur de charge | Edge | 100 capteurs simulés, 1 ev/s chacun, MQTT QoS 1 ; journal `sent.csv` (vérité terrain) | `t_gen`, `t_pub` |
| Broker MQTT | Edge | mosquitto (Docker, persistance) / amqtt (exécution locale) | — |
| Passerelle Edge | Edge | validation, anonymisation GPS, décision locale (alerte si valeur > 40), file SQLite persistante bornée, dédup, envoi par lots compressés (gzip) et signés, reprise exponentielle | `t_edge_rx`, `t_first_try`, `t_edge_tx`, `t_blocked`+cause, `t_edge_down` ; métriques Prometheus |
| Émulateur WAN | Edge | proxy : délai, pertes (retransmissions TCP modélisées), débit 5 Mbit/s, coupure | octets WAN |
| API Cloud | Cloud | vérification HMAC, dédup idempotente, stockage, dashboard web public, export | `t_cloud_rx`, `t_stored`, histogrammes e2e et par segment |
| Prometheus + Grafana | Cloud | métriques, alertes SLO temps réel | — |
| `slo_check` | n'importe où | verdict, attribution, MTTD/MTTR, rapport | — |

## 2. Décomposition de la latence

```
T_total = T_capteur + T_réseau_local + T_edge + T_WAN + T_cloud
T_capteur      = t_pub - t_gen
T_réseau_local = t_edge_rx - t_pub - t_edge_down
T_edge         = t_edge_tx - t_edge_rx - t_blocked + t_edge_down
T_WAN          = t_cloud_rx - t_edge_tx   (+ t_blocked si cause = wan)
T_cloud        = t_stored - t_cloud_rx    (+ t_blocked si cause = cloud)
```
- `t_blocked` : temps passé dans la file Edge pendant une panne de la liaison montante.
  La passerelle connaît la période de panne (premier échec → premier succès) et sa cause :
  timeout réseau = WAN ; refus / HTTP 5xx = Cloud.
- `t_edge_down` : part du délai broker→passerelle due à l'arrêt de la passerelle
  (connue grâce à un battement de cœur persistant).
- Sur plusieurs machines, les horloges sont synchronisées par chrony (installé par Ansible).
  L'erreur résiduelle (quelques ms) est négligeable devant le seuil de 2 s.

## 3. Méthode d'attribution

1. Découpage en fenêtres de 5 s (par `t_gen`). Une fenêtre viole le SLO si moins de 99 %
   de ses événements sont visibles en moins de 2 s, ou si plus de 0,1 % sont perdus.
2. Les fenêtres en violation consécutives forment un **incident**.
3. Composant responsable : le segment dont la latence moyenne augmente le plus par rapport
   à la médiane des fenêtres conformes. Si les pertes dominent : l'Edge si elles
   correspondent à des évictions de sa file ou à son arrêt, sinon « inconnu ».
4. MTTD = (fin de la 1re fenêtre en violation + seuil) − début de la panne.
   MTTR = (fin de la 1re fenêtre conforme suivante + seuil) − début de la panne.
5. Intervalles de confiance à 95 % des percentiles par bootstrap (400 tirages).

## 4. Modèle de menace (STRIDE simplifié)

| Menace | Actif | Mesure en place | Risque résiduel |
|---|---|---|---|
| Usurpation d'un nœud Edge | API `/ingest` | HMAC-SHA256 par nœud, secret hors image | secret volé sur l'Edge physique → rotation manuelle |
| Rejeu de lots capturés | API `/ingest` | horodatage signé ± 5 min + dédup par `event_id` | rejeu dans la fenêtre : sans effet (idempotent) |
| Altération des données en transit | WAN | signature du corps | **pas de chiffrement TLS** sur le prototype → ajouter un reverse-proxy TLS (Caddy) |
| Fuite de données sensibles | positions GPS | anonymisation à ~1 km sur l'Edge | valeurs mesurées en clair |
| Capteur MQTT malveillant | broker Edge | réseau local isolé | broker anonyme → ACL + mot de passe mosquitto |
| Déni de service | dashboard public | file Edge bornée, priorités | pas de limitation de débit HTTP |
| Élévation de privilèges | conteneurs | non root, lecture seule, `cap_drop ALL` | — |
| Accès aux outils d'administration | Grafana, SSH, API admin | pare-feu IP admin, jeton admin | jeton unique partagé |
| Chaîne d'approvisionnement | images | CI reproductible, SBOM Syft, scan Grype (échec si faille critique corrigeable), signature cosign sans clé + attestation SBOM, vérification par Ansible avant lancement (mode `registry`) | image de base `python:3.12-slim` non épinglée par condensat ; mode `build` (par défaut) construit sur le nœud sans signature |
| Bombe de décompression | API `/ingest` | taille compressée ≤ 2 Mo, décompressée ≤ 16 Mo, gzip invalide refusé (400/413) | — |

## 5. Protocole expérimental

- Charge : 100 capteurs × 1 ev/s = 100 ev/s pendant 90 s (≈ 9 000 événements par scénario).
- WAN : 5 Mbit/s pendant tout le test, plus la perturbation du scénario.
- Perturbation injectée à t = 30 s (à t = 25 s pour le quota de stockage), durée de 10 à 30 s.
- Après la charge, on attend que la file Edge soit vide (90 s maximum), puis on exporte.
- Un événement est perdu s'il figure dans `sent.csv` mais pas dans l'export Cloud.
- Ressources : CPU et mémoire (RSS) de chaque composant (processus et ses fils) échantillonnés
  chaque seconde ; un composant relancé pendant une panne est compté sans remise à zéro.
- Réseau : compteurs Prometheus de la passerelle (octets avant / après compression, requêtes)
  et de l'émulateur WAN relevés chaque seconde (`data/network.csv`).
- Énergie : estimation = CPU-s × puissance dynamique par cœur actif (0,9 W Edge, 2,76 W
  Cloud, `slo/slo.yaml`). C'est un **modèle** : il ignore la consommation au repos, la mémoire,
  le disque et le réseau physique. Sous Linux avec Intel RAPL lisible, une mesure du package
  CPU est ajoutée (`data/energy_measured.csv`) ; elle inclut tous les processus de la machine.
- Données brutes conservées : `reports/<scénario>/data/*.csv`, `events_joined.csv`.
- Limite : l'exécution de référence tourne sur une seule machine (PC portable Windows 10,
  Intel Core i5-4310M, 2 cœurs / 4 threads, 16 Go, Python 3.13) : Edge et Cloud partagent le
  même CPU. Le WAN est émulé au niveau applicatif (`tc netem` sert sur les VM Linux réelles).
