#!/usr/bin/env bash
# Arrête le broker MQTT Edge pendant N secondes (défaut 15).
set -euo pipefail; cd "$(dirname "$0")/.."; source faults/_env.sh
ssh_edge "sudo docker stop edgeslo-mosquitto" >/dev/null; log_fault "broker_down"
sleep "${1:-15}"
ssh_edge "sudo docker start edgeslo-mosquitto" >/dev/null; log_fault "broker_up"
