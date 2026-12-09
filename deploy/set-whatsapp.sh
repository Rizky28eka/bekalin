#!/usr/bin/env bash
# Menyalakan WhatsApp di server. Dijalankan di server sebagai root:  bash /opt/bekalin/deploy/set-whatsapp.sh
# Nilai rahasia diminta lewat prompt tersembunyi (tidak muncul di layar, argumen, atau riwayat shell).
# Bila aplikasi gagal mulai atau jabat tangan webhook gagal, berkas konfigurasi dikembalikan seperti semula.
set -euo pipefail

ENV_FILE=/etc/bekalin/env
DOMAIN="${DOMAIN:-bekalin.hellobolo.id}"
[ "$(id -u)" -eq 0 ] || { echo "jalankan sebagai root" >&2; exit 1; }
[ -f "$ENV_FILE" ] || { echo "$ENV_FILE tidak ada; jalankan install-server.sh dulu" >&2; exit 1; }

get() { grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- || true; }
ask() { local v; read -r -s -p "$1: " v; echo >&2; printf '%s' "$v"; }

echo "Ambil tiga nilai ini dari Meta (WhatsApp > API Setup dan App settings > Basic):"
PHONE_ID="$(read -r -p 'Phone number ID: ' v; printf '%s' "$v")"
TOKEN="$(ask 'Access token (token permanen)')"
APP_SECRET="$(ask 'App secret')"
for pair in "Phone number ID:$PHONE_ID" "Access token:$TOKEN" "App secret:$APP_SECRET"; do
  [ -n "${pair#*:}" ] || { echo "${pair%%:*} kosong; dibatalkan" >&2; exit 1; }
done
case "$PHONE_ID" in *[!0-9]*) echo "Phone number ID hanya berisi angka; dibatalkan" >&2; exit 1;; esac

VERIFY="$(get WHATSAPP_VERIFY_TOKEN)"
[ -n "$VERIFY" ] || VERIFY="$(openssl rand -hex 16)"

BACKUP="$(mktemp /root/bekalin-env.XXXXXX)"
cp -p "$ENV_FILE" "$BACKUP"
rollback() { cp -p "$BACKUP" "$ENV_FILE"; systemctl restart bekalin || true; echo "dikembalikan ke konfigurasi sebelumnya" >&2; }

set_kv() {  # ganti atau tambah KEY=VALUE tanpa menampilkan nilainya
  local key="$1" val="$2" tmp; tmp="$(mktemp)"
  grep -v -E "^${key}=" "$ENV_FILE" > "$tmp" || true
  printf '%s=%s\n' "$key" "$val" >> "$tmp"
  cat "$tmp" > "$ENV_FILE"; rm -f "$tmp"
}
set_kv WHATSAPP_ENABLED true
set_kv WHATSAPP_VERIFY_TOKEN "$VERIFY"
set_kv WHATSAPP_APP_SECRET "$APP_SECRET"
set_kv WHATSAPP_TOKEN "$TOKEN"
set_kv WHATSAPP_PHONE_NUMBER_ID "$PHONE_ID"
grep -q '^WHATSAPP_TEMPLATE_NAME=' "$ENV_FILE" || set_kv WHATSAPP_TEMPLATE_NAME bekalin_notifikasi
grep -q '^WHATSAPP_TEMPLATE_LANGUAGE=' "$ENV_FILE" || set_kv WHATSAPP_TEMPLATE_LANGUAGE id
chown root:bekalin "$ENV_FILE"; chmod 640 "$ENV_FILE"

systemctl restart bekalin
sleep 3
if ! systemctl is-active --quiet bekalin; then
  journalctl -u bekalin -n 6 --no-pager | sed 's/^/   /' >&2
  rollback; rm -f "$BACKUP"; exit 1
fi

echo "== uji jabat tangan webhook (Meta akan melakukan hal yang sama)"
CHALLENGE="uji-$(openssl rand -hex 4)"
GOT="$(curl -s -m 10 "http://127.0.0.1:8000/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=${VERIFY}&hub.challenge=${CHALLENGE}")"
BAD="$(curl -s -m 10 -o /dev/null -w '%{http_code}' "http://127.0.0.1:8000/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=salah&hub.challenge=x")"
UNSIGNED="$(curl -s -m 10 -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:8000/webhooks/whatsapp -d '{}')"
if [ "$GOT" != "$CHALLENGE" ] || [ "$BAD" != "403" ] || [ "$UNSIGNED" != "401" ]; then
  echo "jabat tangan tidak sesuai (jawaban='$GOT', token salah=$BAD, tanpa tanda tangan=$UNSIGNED)" >&2
  rollback; rm -f "$BACKUP"; exit 1
fi
rm -f "$BACKUP"
echo "   token benar dijawab, token salah ditolak (403), permintaan tanpa tanda tangan ditolak (401)"

echo
echo "WhatsApp menyala. Di Meta (WhatsApp > Configuration > Webhook) isi:"
echo "   Callback URL : https://${DOMAIN}/webhooks/whatsapp"
echo "   Verify token : ${VERIFY}"
echo "   lalu klik Verify and save, dan langganan (subscribe) field: messages"
echo "Token verifikasi di atas bukan rahasia dari Meta; token akses dan app secret tidak ditampilkan."
