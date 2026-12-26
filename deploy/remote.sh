#!/usr/bin/env bash
# Команда для deploy/server.sh из GitHub Actions: deploy/remote.sh rollback. Ключ — в DEPLOY_SSH_KEY.
set -euo pipefail

key=$(mktemp)
trap 'rm -f "$key"' EXIT
printf '%s\n' "$DEPLOY_SSH_KEY" > "$key"

ssh -i "$key" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=15 \
    -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$(dirname "$0")/known_hosts" \
    deploy@195.200.17.248 "$*"
