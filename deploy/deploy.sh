#!/usr/bin/env bash
# Dijalankan dari komputer pengembang: membangun panel, mengirim kode ke server, lalu menjalankan pemasangan.
# Contoh: DEPLOY_HOST=root@179.67.230.109 ./deploy/deploy.sh
set -euo pipefail
HOST="${DEPLOY_HOST:?isi DEPLOY_HOST, mis. root@179.67.230.109}"
SSH_OPTS="${SSH_OPTS:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "== bangun panel (basis /panel/)"
(cd "$ROOT/admin" && npm ci --silent && npm run build:prod)

echo "== kirim ke $HOST"
ssh $SSH_OPTS "$HOST" 'install -d -m 755 /opt/bekalin'
rsync -az --delete -e "ssh $SSH_OPTS" \
  --exclude '.venv' --exclude '__pycache__' --exclude '.env' --exclude '.dev-db' --exclude 'tests' \
  "$ROOT/backend/" "$HOST:/opt/bekalin/backend/"
rsync -az --delete -e "ssh $SSH_OPTS" "$ROOT/deploy/" "$HOST:/opt/bekalin/deploy/"
rsync -az --delete -e "ssh $SSH_OPTS" "$ROOT/landing/" "$HOST:/opt/bekalin/landing/"
rsync -az --delete -e "ssh $SSH_OPTS" "$ROOT/admin/dist/" "$HOST:/opt/bekalin/admin-dist/"

echo "== pasang di server"
ssh $SSH_OPTS "$HOST" 'bash /opt/bekalin/deploy/install-server.sh'
