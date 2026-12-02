# EdgeSLO — SLA outillée de bout en bout (Projet Cloud, projet 3)

Système Edge–Cloud instrumenté et outil qui **vérifie un SLO, attribue chaque violation
au segment responsable** et produit un rapport (fenêtre de violation, p50/p95/p99,
MTTD/MTTR, impact utilisateur, correction proposée).

```
 EDGE (site)                                              CLOUD (AWS EC2)
┌──────────────────────────────────────────────┐       ┌──────────────────────────────┐
│ Générateur   MQTT    Passerelle Edge         │  WAN  │ API d'ingestion   Dashboard   │
│ de charge ─► broker ─► filtrage, anonymisation├──────►│ (HMAC, dédup) ─► web public  │
│ 100 capteurs (QoS1)   décision locale,       │ 5Mb/s │ SQLite           Prometheus  │
│                       file SQLite persistante │       │                  Grafana     │
└──────────────────────────────────────────────┘       └──────────────────────────────┘
           T_total = T_capteur + T_réseau_local + T_edge + T_WAN + T_cloud
```

**SLO vérifié** (`slo/slo.yaml`) : *sous 100 clients et un WAN à 5 Mbit/s, 99 % des
événements apparaissent dans le dashboard en moins de 2 s, avec moins de 0,1 % de pertes.*

## Arborescence

| Dossier | Contenu |
|---|---|
| `src/edgeslo/` | code : `load_generator`, `edge_gateway`, `wan_emulator`, `cloud_api` (+ dashboard), `slo_check` (outil SLO) |
| `slo/slo.yaml` | définition du SLO |
| `experiments/` | `scenarios.yaml`, `run_local.py` (tout sur une machine), `run_remote.py` (démo sur les IP fournies) |
| `faults/` | scripts de panne : `netem.sh` (tc netem), `wan.sh`, `cloud_down.sh`, `broker_down.sh`, `edge_restart.sh`, `edge_storage_full.sh` |
| `deploy/terraform/` | VM AWS (Cloud, + Edge optionnelle), pare-feu, inventaire Ansible généré |
| `deploy/ansible/` | déploiement depuis des machines vierges (Docker, chrony, image, secrets, services) |
| `deploy/docker/` | Dockerfile unique, compose Edge / Cloud / tout-en-un |
| `monitoring/` | Prometheus (+ règles d'alerte SLO) et dashboard Grafana provisionné |
| `tests/` | tests unitaires (`pytest`) |
| `reports/` | résultats des 7 scénarios : rapports, données brutes, graphiques |
| `docs/` | architecture, modèle de menace, protocole |

## 1. Tester en local (5 minutes, sans Docker ni cloud)

```bash
pip install -r requirements.txt
pytest -q                                              # 16 tests
python experiments/run_local.py --scenario nominal     # ~2 min
python experiments/run_local.py --all                  # les 7 scénarios, ~15 min
```
Chaque scénario écrit `reports/<scénario>/rapport_slo.md` (+ `verdict.json`,
`events_joined.csv`, `windows.csv`, graphiques PNG, journaux des composants).

Pendant un test, le dashboard est ouvert sur http://localhost:8000.

L'outil SLO s'utilise aussi seul, sur n'importe quelles données exportées :
```bash
python -m edgeslo.slo_check --events events.csv --sent sent.csv \
       --faults faults.csv --drops edge_drops.csv --slo slo/slo.yaml --out reports/x
# code retour 0 = SLO respecté, 2 = SLO violé (utilisable en CI)
```

## 2. Tout sur une machine avec Docker

```bash
cp deploy/docker/.env.example deploy/docker/.env      # mettre des secrets
make docker-up              # Linux
make docker-up-desktop      # Windows / macOS (Docker Desktop) : ajoute docker-compose.desktop.yml
# Dashboard http://localhost:8000 · Grafana http://localhost:3000 · Prometheus :9090
docker compose -f deploy/docker/docker-compose.local.yml --env-file deploy/docker/.env \
       run --rm loadgen --duration 90
```

## 3. Déploiement réel depuis des machines vierges

Prérequis sur le poste : Terraform ≥ 1.5, Ansible ≥ 2.15 (`pip install ansible`), une clé SSH.
Sous Windows, Ansible ne tourne pas nativement : utiliser WSL (Ubuntu) pour tout ce qui suit.
Le compte AWS doit avoir un VPC par défaut dans la région (cas normal d'un compte neuf).
Les machines cibles : Ubuntu 22.04 ou 24.04, utilisateur avec `sudo`, accès Internet
(paquets apt, Docker Hub, PyPI).

```bash
# a) Infrastructure (clés AWS fournies par l'enseignant, dans l'environnement)
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...
cp deploy/terraform/terraform.tfvars.example deploy/terraform/terraform.tfvars   # ton IP
make infra                      # crée les VM et deploy/ansible/inventory.ini

# b) Secrets (jamais dans le dépôt)
cp deploy/ansible/group_vars/all/vault.yml.example deploy/ansible/group_vars/all/vault.yml
ansible-vault encrypt deploy/ansible/group_vars/all/vault.yml

# c) Déploiement + démarrage
make deploy
```

### Démo live sur les IP fournies (redéploiement en quelques minutes)

Sans Terraform : écrire les deux IP dans `deploy/ansible/inventory.ini`
(modèle : `inventory.ini.example` ; changer `ansible_user` si ce n'est pas `ubuntu`).
Ports à ouvrir sur ces machines :

| Machine | Port | Depuis | Usage |
|---|---|---|---|
| Cloud | 22 | ton poste | SSH (Ansible) |
| Cloud | 8000 | tout le monde | dashboard public + API d'ingestion signée |
| Cloud | 3000, 9090 | ton poste | Grafana, Prometheus |
| Edge | 22 | ton poste | SSH |
| Edge | 8080, 9100, 9101 | IP Cloud + ton poste | émulateur WAN, métriques, admin Edge |

Puis :

```bash
make deploy                       # chronométrer lors de la répétition (la construction de l'image est l'étape la plus longue)
export ADMIN_TOKEN=<valeur du vault>
python experiments/run_remote.py --edge <IP_EDGE> --cloud <IP_CLOUD> \
       --scenario nominal --scenario cloud_down        # régime nominal puis panne
```
L'orchestrateur mesure l'écart d'horloge entre ton poste et l'Edge et recale les
instants de panne ; garde quand même l'heure de ton poste synchronisée automatiquement.

Déroulé conseillé : 1) dashboard + Grafana en régime nominal ; 2) `faults/cloud_down.sh 30`
(ou `faults/wan.sh cut`) ; 3) montrer la violation (badge rouge, alerte Prometheus,
backlog Edge qui monte) ; 4) retour à la normale, file vidée sans perte ;
5) ouvrir le `rapport_slo.md` généré (composant responsable, MTTD, MTTR).

## Scénarios et perturbations

| Scénario | Perturbation | Ce qu'on démontre |
|---|---|---|
| `nominal` | aucune | marge du SLO en régime normal |
| `nominal_sans_compression` | aucune, lots Edge non compressés | référence pour l'efficacité réseau et l'énergie |
| `wan_degrade` | +100 ms, 1 % de pertes | dégradation absorbée |
| `wan_cut` | coupure WAN 30 s | mode déconnecté, file locale, reprise sans perte |
| `cloud_down` | Cloud arrêté 30 s | attribution au Cloud, reprise |
| `broker_down` | broker MQTT arrêté 15 s | file côté capteurs (QoS 1) |
| `edge_storage_full` | file Edge limitée + coupure WAN | évictions mesurées, alertes prioritaires gardées |
| `edge_restart` | passerelle tuée 10 s | persistance de la file, sessions MQTT |

## Sécurité (résumé)

- Identité des nœuds : chaque lot Edge→Cloud est signé HMAC-SHA256 avec un secret par
  nœud, horodaté (anti-rejeu ± 5 min) ; le Cloud refuse tout lot non signé.
- Secrets externes : injectés par `.env` (0600) généré par Ansible depuis un vault chiffré ;
  absents des images et du dépôt (`.gitignore`).
- Moindre privilège : conteneurs non root, système de fichiers en lecture seule,
  `cap_drop: ALL`, `no-new-privileges` ; pare-feu AWS limité à l'IP admin sauf le dashboard.
- Données sensibles : la position GPS précise est réduite à une zone d'environ 1 km sur l'Edge, avant le WAN.
- Images vérifiées : à chaque push sur `main`, la CI construit l'image multi-architecture
  (amd64/arm64), produit son SBOM (Syft, SPDX), la scanne (Grype : échec si faille critique
  corrigeable), la publie sur `ghcr.io/doudann/edgeslo` et la **signe avec cosign** (sans clé,
  identité OIDC du workflow) avec le SBOM en attestation. Avec `edgeslo_image_source: registry`
  (`deploy/ansible/group_vars/all/vars.yml`), Ansible **vérifie la signature avant de lancer
  l'image** et s'arrête si elle ne vient pas du workflow `ci.yml` de la branche `main`.
  Le paquet GHCR doit être rendu public (GitHub → Packages → edgeslo → Package settings).

Vérifier une image à la main :
```bash
cosign verify ghcr.io/doudann/edgeslo:main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity https://github.com/doudann/edgeslo/.github/workflows/ci.yml@refs/heads/main
```

## Énergie et efficacité réseau

- **Réseau** : la passerelle envoie des lots (jusqu'à 100 événements) compressés en gzip ;
  la signature HMAC couvre les octets réellement transmis. Le Cloud décompresse avec une
  taille maximale (protection contre les « bombes » gzip). Chaque rapport donne les octets
  WAN par événement, le taux de compression et le **volume WAN évité** par rapport à une
  référence naïve (une requête par événement, sans compression). Le scénario
  `nominal_sans_compression` mesure l'effet de la compression seule.
- **Énergie** : estimée à partir du CPU réellement consommé par chaque composant
  (CPU-s × puissance dynamique par cœur : 0,9 W Edge type Raspberry Pi 4, 2,76 W par vCPU AWS
  selon Cloud Carbon Footprint ; hypothèses dans `slo/slo.yaml`). Résultat en **joules par
  1000 événements livrés**, par nœud. Sous Linux avec Intel RAPL lisible, l'orchestrateur
  ajoute une mesure réelle du package CPU (borne haute).
- **Grafana** : puissance estimée, J / 1000 événements, octets WAN par événement et taux de
  compression en temps réel.

Détails : `docs/architecture.md`.
