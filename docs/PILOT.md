# Panduan pilot Bekalin

Panduan memasang Bekalin untuk **satu usaha** (satu instalasi per klien) tanpa Docker, mengujinya, dan
memutuskan apakah pilot boleh dimulai. Tulisan ini untuk orang yang memasang dan menjalankan sistemnya.

## 1. Syarat sebelum mulai

| Kebutuhan | Keterangan |
| --- | --- |
| Server Linux (VPS) | 1 vCPU dan 1 GB RAM cukup untuk satu usaha kecil |
| PostgreSQL 16+ | satu database, mis. `bekalin` |
| Python 3.12+ dan `uv` | untuk API |
| Node.js 24+ | hanya untuk membangun panel (`npm run build`) |
| Domain dengan HTTPS | panel dan webhook wajib lewat HTTPS; aplikasi menolak jalan tanpa `COOKIE_SECURE=true` |
| Akun WhatsApp Business Platform (Meta) | nomor, token, app secret, dan templat yang disetujui |
| Rekening untuk menerima transfer | tujuan transfer yang ditampilkan ke pelanggan |

## 2. Pasang

```bash
git clone https://github.com/Rizky28eka/bekalin.git && cd bekalin
cd backend && uv venv .venv && VIRTUAL_ENV=.venv uv sync --active
cd ../admin && npm ci && npm run build        # hasil di admin/dist, dilayani sebagai berkas statis
```

Buat `backend/.env` (jangan di-commit) dari `backend/.env.example`, lalu isi **setidaknya**:

```ini
ENVIRONMENT=production
DATABASE_URL=postgresql+psycopg://bekalin:KATA_SANDI_DB@127.0.0.1:5432/bekalin
SESSION_SECRET=<hasil: openssl rand -hex 32>
COOKIE_SECURE=true
TIMEZONE=Asia/Jakarta
CUTOFF_TIME=18:00
SCHEDULER_ENABLED=true            # hanya SATU proses API yang perlu menyalakannya, tetapi aman bila lebih
ADMIN_TOPUP_LIMIT=500000

WHATSAPP_ENABLED=true
WHATSAPP_VERIFY_TOKEN=<teks acak buatan Anda, dipakai saat mendaftarkan webhook>
WHATSAPP_APP_SECRET=<dari Meta>
WHATSAPP_TOKEN=<token akses permanen dari Meta>
WHATSAPP_PHONE_NUMBER_ID=<dari Meta>
WHATSAPP_TEMPLATE_NAME=bekalin_notifikasi
WHATSAPP_TEMPLATE_LANGUAGE=id

PAYMENT_ENABLED=true
PAYMENT_WEBHOOK_SECRET=<openssl rand -hex 24>
PAYMENT_INSTRUCTIONS=BCA 1234567890 a.n. Nama Usaha
FAILED_DELIVERY_RULE=refund       # atau charge
```

Aplikasi **menolak mulai** bila SESSION_SECRET lemah, cookie tidak aman, atau kredensial WhatsApp atau
pembayaran yang dinyalakan belum lengkap. Pesannya menyebut apa yang kurang.

Migrasi database lalu pemilik pertama (kata sandi diminta lewat prompt):

```bash
cd backend && .venv/bin/python -m alembic upgrade head
.venv/bin/python -m bekalin_api.create_user --username <nama> --role owner
```

Jalankan API sebagai layanan systemd, dan layani `admin/dist` dengan nginx (atau server web lain) sambil
meneruskan `/api` dan `/webhooks` ke API:

```ini
# /etc/systemd/system/bekalin.service
[Service]
WorkingDirectory=/opt/bekalin/backend
ExecStart=/opt/bekalin/backend/.venv/bin/uvicorn bekalin_api.main:app --host 127.0.0.1 --port 8000
Restart=always
User=bekalin
```

```nginx
location /api/      { proxy_pass http://127.0.0.1:8000; }
location /webhooks/ { proxy_pass http://127.0.0.1:8000; }
location /          { root /opt/bekalin/admin/dist; try_files $uri /index.html; }
```

Endpoint pengembangan (`/dev/*`) otomatis mati (404) di luar `ENVIRONMENT=development`.

## 3. Pasang WhatsApp

1. Di Meta Business Manager, buat aplikasi WhatsApp Business Platform dan catat nomor, token permanen, dan app secret.
2. Daftarkan webhook `https://DOMAIN/webhooks/whatsapp` dengan verify token yang sama dengan `.env`, dan langganan pesan masuk.
3. Buat satu **templat pesan** (kategori *Utility*, bahasa Indonesia) bernama `bekalin_notifikasi`. Meta menolak templat yang diawali atau diakhiri variabel, jadi pakai:

   ```text
   Pemberitahuan dari Bekalin: {{1}} Terima kasih.
   ```

   Contoh isi variabel untuk pengajuan: `Pesanan Jum, 11 Des 2026 terkonfirmasi dan ditagih dari saldo.`
   Sistem hanya mengirim satu variabel itu, jadi satu templat cukup untuk semua pesan di luar jendela 24 jam.
4. Tunggu persetujuan. Tanpa templat yang disetujui, pesan ke pelanggan di luar jendela 24 jam gagal (dicatat di log, tidak membatalkan penagihan).

## 4. Pasang pembayaran

Versi ini menerima pembayaran lewat transfer dengan **kode referensi** dan webhook bertanda tangan. Belum ada
integrasi gerbang tertentu (virtual account atau QRIS): penyedia harus dipetakan ke isi webhook berikut.

```http
POST /webhooks/payment
X-Signature: <HMAC-SHA256 hex dari badan permintaan, kunci PAYMENT_WEBHOOK_SECRET>
{"event_id": "id unik kejadian", "reference": "BKL1A2B3C4D", "amount": 50000, "status": "paid"}
```

Pembayaran yang kodenya tidak dikenal, jumlahnya beda, atau dobel masuk antrean **Pembayaran** di panel untuk
diputuskan admin; tidak pernah dikreditkan otomatis.

## 5. Data awal lewat panel

Masuk sebagai pemilik lalu isi: **Paket** (harga, diskon mingguan dan bulanan), **Bahan dan resep** (bahan,
alergen, resep, margin aman, varian), **Zona dan jadwal**, **Hari libur dapur**, **Voucher** bila perlu, dan
buat pengguna admin, juru masak, dan kurir di **Pengguna** (kata sandi minimal 10 karakter).

## 6. Cadangan dan pemulihan

```bash
# harian, mis. dari cron pukul 02.00
pg_dump -Fc "$DATABASE_URL_TANPA_DRIVER" > /var/backups/bekalin-$(date +%F).dump
# pulihkan ke database kosong
pg_restore --clean --if-exists -d bekalin /var/backups/bekalin-2026-12-10.dump
```

Uji pemulihan **sekali sebelum pilot** pada database terpisah. Buku besar hanya bisa ditambah, jadi cadangan
adalah satu-satunya jalan mundur bila terjadi salah operasi.

## 7. Daftar periksa go/no-go

Pilot boleh dimulai bila **semua** butir terpenuhi:

- [ ] CI hijau pada commit yang dipasang (`backend`, `admin`, `e2e`).
- [ ] Aplikasi mulai tanpa pesan "konfigurasi produksi tidak aman".
- [ ] Pemilik bisa masuk lewat HTTPS dan cookie sesi bertanda `Secure`.
- [ ] Templat `bekalin_notifikasi` berstatus **disetujui** di Meta.
- [ ] Satu pelanggan uji menyapa nomor WhatsApp usaha, mendaftar, dan menerima balasan menu.
- [ ] Satu pelanggan uji meminta isi saldo di chat, mentransfer nominal kecil dengan kode referensi, dan saldonya bertambah otomatis (pembayaran **nyata**, bukan simulasi).
- [ ] Pelanggan uji memesan, batas jam lewat, pesanan ditagih otomatis, dan pesan konfirmasi sampai ke WhatsApp.
- [ ] Kurir uji membuka rute dan mencatat satu pengiriman.
- [ ] Cadangan dibuat dan dipulihkan ke database terpisah.
- [ ] Pemilik tahu cara memutuskan pembayaran di antrean dan menutup hari libur dapur.

Bila semuanya terpenuhi, beri tag `v1.0-pilot` pada commit yang diuji.

## 8. Batasan yang perlu diketahui pemilik

- Belum ada integrasi gerbang pembayaran tertentu; transfer dicocokkan lewat kode referensi.
- Pelanggan belum diberi tahu menjelang berakhirnya masa langganan mingguan atau bulanan.
- Alergen yang belum ditandai pada bahan tidak terdeteksi; ini alat bantu, bukan jaminan medis.
- Belum ada data biaya, jadi laporan adalah pendapatan dan jumlah, bukan laba.
- Hadiah referral cair hanya bila kurir mencatat pengiriman pertama sebagai terkirim.
- WhatsApp dan pembayaran baru diuji terhadap layanan tiruan sampai langkah di bagian 7 dijalankan.
