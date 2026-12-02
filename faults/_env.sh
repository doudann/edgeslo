# Variables communes aux scripts de panne (à exporter avant usage) :
#   export EDGE=203.0.113.20 CLOUD=203.0.113.10 ADMIN_TOKEN=... SSH_KEY=~/.ssh/id_ed25519
: "${EDGE:?export EDGE=<ip edge>}" "${CLOUD:?export CLOUD=<ip cloud>}" "${ADMIN_TOKEN:?export ADMIN_TOKEN=...}"
SSH_USER="${SSH_USER:-ubuntu}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/id_ed25519}"
ssh_edge()  { ssh -i "$SSH_KEY" -o StrictHostKeyChecking=no "$SSH_USER@$EDGE" "$@"; }
ssh_cloud() { ssh -i "$SSH_KEY" -o StrictHostKeyChecking=no "$SSH_USER@$CLOUD" "$@"; }
log_fault() { mkdir -p data; echo "$(date +%s.%N),$1" >> data/faults_manual.log; echo "[$(date +%T)] $1"; }
