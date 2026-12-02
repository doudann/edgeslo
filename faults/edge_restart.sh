#!/usr/bin/env bash
# Arrêt brutal de la passerelle Edge puis redémarrage après N secondes (défaut 10).
set -euo pipefail; cd "$(dirname "$0")/.."; source faults/_env.sh
ssh_edge "sudo docker kill edgeslo-edge-gateway" >/dev/null; log_fault "edge_killed"
sleep "${1:-10}"
ssh_edge "sudo docker start edgeslo-edge-gateway" >/dev/null; log_fault "edge_started"
