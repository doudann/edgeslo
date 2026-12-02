#!/usr/bin/env bash
# Vraie perturbation réseau sur l'interface du nœud Edge (tc netem).
#   ./netem.sh on 100 1      -> +100 ms de délai, 1 % de pertes
#   ./netem.sh rate 5        -> débit limité à 5 Mbit/s
#   ./netem.sh off
set -euo pipefail; cd "$(dirname "$0")/.."; source faults/_env.sh
IFACE="${IFACE:-eth0}"
case "${1:-}" in
  on)   ssh_edge "sudo tc qdisc replace dev $IFACE root netem delay ${2:-100}ms loss ${3:-1}%"; log_fault "netem_on delay=${2:-100}ms loss=${3:-1}%";;
  rate) ssh_edge "sudo tc qdisc replace dev $IFACE root tbf rate ${2:-5}mbit burst 32kbit latency 400ms"; log_fault "netem_rate ${2:-5}mbit";;
  off)  ssh_edge "sudo tc qdisc del dev $IFACE root" || true; log_fault "netem_off";;
  *) echo "usage: $0 on [delay_ms] [loss_pct] | rate [mbit] | off"; exit 1;;
esac
