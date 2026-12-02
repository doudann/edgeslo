#!/usr/bin/env bash
# Saturation du stockage Edge.
#   ./edge_storage_full.sh quota 1000   -> file locale limitée à 1000 événements
#   ./edge_storage_full.sh disk         -> remplit réellement le disque du nœud (fallocate)
#   ./edge_storage_full.sh restore
set -euo pipefail; cd "$(dirname "$0")/.."; source faults/_env.sh
case "${1:-}" in
  quota)   curl -s -X POST "http://$EDGE:9101/admin/capacity?max_queue=${2:-1000}" -H "X-Admin-Token: $ADMIN_TOKEN"; echo; log_fault "edge_quota ${2:-1000}";;
  disk)    ssh_edge 'FREE=$(df --output=avail -B1 / | tail -1); sudo fallocate -l $((FREE - 50*1024*1024)) /var/tmp/edgeslo_fill'; log_fault "edge_disk_full";;
  restore) curl -s -X POST "http://$EDGE:9101/admin/capacity?max_queue=200000" -H "X-Admin-Token: $ADMIN_TOKEN"; echo
           ssh_edge 'sudo rm -f /var/tmp/edgeslo_fill'; log_fault "edge_storage_restore";;
  *) echo "usage: $0 quota [n] | disk | restore"; exit 1;;
esac
