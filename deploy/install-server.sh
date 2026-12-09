#!/usr/bin/env bash
# Dijalankan SEBAGAI ROOT di server, dari folder /opt/bekalin yang sudah berisi kode (lihat deploy.sh).
# Idempotent: aman diulang. Tidak memakai Docker. Tidak menyentuh firewall, situs nginx lain, atau database lain.
set -euo pipefail

DOMAIN="${DOMAIN:-bekalin.hellobolo.id}"
APP=/opt/bekalin
ENV_FILE=/etc/bekalin/env
SITE=/var/www/bekalin/site

[ "$(id -u)" -eq 0 ] || { echo "jalankan sebagai root" >&2; exit 1; }
cd "$APP"

echo "== paket sistem"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq nginx postgresql python3 python3-venv python3-pip openssl rsync certbot python3-certbot-nginx dnsutils curl >/dev/null

echo "== pengguna dan folder"
id bekalin >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin bekalin
install -d -m 750 -o root -g bekalin /etc/bekalin
install -d -m 755 "$SITE" /var/backups/bekalin

echo "== database"
systemctl enable --now postgresql >/dev/null
if [ ! -f "$ENV_FILE" ]; then
  DB_PASS="$(openssl rand -hex 24)"
  runuser -u postgres -- psql -v ON_ERROR_STOP=1 -c "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='bekalin') THEN CREATE ROLE bekalin LOGIN PASSWORD '$DB_PASS'; ELSE ALTER ROLE bekalin PASSWORD '$DB_PASS'; END IF; END \$\$;" >/dev/null
  runuser -u postgres -- psql -tc "SELECT 1 FROM pg_database WHERE datname='bekalin'" | grep -q 1 \
    || runuser -u postgres -- createdb -O bekalin bekalin
  (umask 027; cat > "$ENV_FILE" <<ENVEOF
ENVIRONMENT=production
DATABASE_URL=postgresql+psycopg://bekalin:${DB_PASS}@127.0.0.1:5432/bekalin
SESSION_SECRET=$(openssl rand -hex 32)
COOKIE_SECURE=true
TIMEZONE=Asia/Jakarta
CUTOFF_TIME=18:00
SCHEDULER_ENABLED=true
ADMIN_TOPUP_LIMIT=500000
FAILED_DELIVERY_RULE=refund
# Nyalakan setelah kredensialnya ada (lihat docs/PILOT.md bagian 3 dan 4):
WHATSAPP_ENABLED=false
PAYMENT_ENABLED=false
ENVEOF
  )
  chown root:bekalin "$ENV_FILE"; chmod 640 "$ENV_FILE"
  echo "   $ENV_FILE dibuat (rahasia dibuat acak, tidak ditampilkan)"
else
  echo "   $ENV_FILE sudah ada, tidak diubah"
fi

echo "== python"
[ -d "$APP/venv" ] || python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install -q --upgrade pip
"$APP/venv/bin/pip" install -q -r "$APP/deploy/requirements.txt"
chmod -R a+rX "$APP/venv"
chown -R bekalin:bekalin "$APP/backend"

echo "== migrasi"
runuser -u bekalin -- bash -c "set -a; . $ENV_FILE; set +a; cd $APP/backend && $APP/venv/bin/python -m alembic upgrade head"

echo "== situs statis"
rsync -a --delete --exclude panel "$APP/landing/" "$SITE/" --exclude make-og.mjs --exclude og-source.html
rsync -a --delete "$APP/admin-dist/" "$SITE/panel/"
chmod -R a+rX "$SITE"

echo "== layanan"
install -m 644 "$APP/deploy/bekalin.service" /etc/systemd/system/bekalin.service
systemctl daemon-reload
systemctl enable bekalin >/dev/null
systemctl restart bekalin

echo "== nginx"
install -m 644 "$APP/deploy/bekalin-headers.conf" /etc/nginx/snippets/bekalin-headers.conf
install -m 644 "$APP/deploy/bekalin-proxy.conf" /etc/nginx/snippets/bekalin-proxy.conf
install -m 644 "$APP/deploy/bekalin-limits.conf" /etc/nginx/conf.d/bekalin-limits.conf
install -m 644 "$APP/deploy/nginx-bekalin.conf" /etc/nginx/sites-available/bekalin
ln -sf /etc/nginx/sites-available/bekalin /etc/nginx/sites-enabled/bekalin
# Konfigurasi bawaan nginx (default) sengaja TIDAK dihapus: server ini bisa melayani situs lain.
nginx -t
systemctl reload nginx

echo "== HTTPS"
if [ -f "/etc/letsencrypt/live/$DOMAIN/fullchain.pem" ]; then
  echo "   sertifikat sudah ada; memasang ulang blok HTTPS pada konfigurasi terbaru"
  certbot install --nginx --cert-name "$DOMAIN" --non-interactive --redirect
else
  HERE_IP="$(curl -s -m 8 https://api.ipify.org || true)"
  DNS_IP="$(dig +short "$DOMAIN" A | tail -1)"
  if [ -n "$HERE_IP" ] && [ "$HERE_IP" = "$DNS_IP" ]; then
    certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos --register-unsafely-without-email --redirect
  else
    echo "   DNS $DOMAIN ($DNS_IP) belum menunjuk ke server ini ($HERE_IP); lewati sertifikat" >&2
  fi
fi

echo "== cadangan harian"
cat > /etc/cron.daily/bekalin-backup <<'CRONEOF'
#!/bin/sh
set -e
umask 077
runuser -u postgres -- pg_dump -Fc bekalin > /var/backups/bekalin/bekalin-$(date +%F).dump
find /var/backups/bekalin -name 'bekalin-*.dump' -mtime +14 -delete
CRONEOF
chmod 755 /etc/cron.daily/bekalin-backup

echo "== cek"
sleep 2
systemctl is-active bekalin
curl -fsS http://127.0.0.1:8000/health && echo
echo "selesai. Buat pemilik pertama: bash $APP/deploy/create-owner.sh"
