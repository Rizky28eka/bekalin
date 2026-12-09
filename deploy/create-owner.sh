#!/usr/bin/env bash
# Membuat pemilik pertama di server. Kata sandi diminta lewat prompt (tidak muncul di argumen atau riwayat).
set -euo pipefail
read -r -p "Nama pengguna pemilik: " NAME
runuser -u bekalin -- bash -c "set -a; . /etc/bekalin/env; set +a; cd /opt/bekalin/backend && /opt/bekalin/venv/bin/python -m bekalin_api.create_user --username '$NAME' --role owner"
