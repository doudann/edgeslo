#!/usr/bin/env bash
# Perturbations via l'émulateur WAN (aucun droit root nécessaire).
#   ./wan.sh degrade 100 1   |  ./wan.sh cut  |  ./wan.sh restore  |  ./wan.sh status
set -euo pipefail; cd "$(dirname "$0")/.."; source faults/_env.sh
api() { curl -s -X "$1" "http://$EDGE:8080/_wan/config" -H "X-Admin-Token: $ADMIN_TOKEN" -H 'Content-Type: application/json' ${2:+-d "$2"}; echo; }
case "${1:-}" in
  degrade) api POST "{\"delay_ms\":${2:-100},\"loss_pct\":${3:-1}}"; log_fault "wan_degrade";;
  cut)     api POST '{"down":true}'; log_fault "wan_down";;
  restore) api POST '{"down":false,"delay_ms":0,"loss_pct":0}'; log_fault "wan_restore";;
  status)  api GET;;
  *) echo "usage: $0 degrade [delay_ms] [loss_pct] | cut | restore | status"; exit 1;;
esac
