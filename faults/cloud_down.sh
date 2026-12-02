#!/usr/bin/env bash
# Rend le service Cloud indisponible pendant N secondes (défaut 30).
set -euo pipefail; cd "$(dirname "$0")/.."; source faults/_env.sh
ssh_cloud "sudo docker stop edgeslo-cloud-api" >/dev/null; log_fault "cloud_down"
sleep "${1:-30}"
ssh_cloud "sudo docker start edgeslo-cloud-api" >/dev/null; log_fault "cloud_up"
