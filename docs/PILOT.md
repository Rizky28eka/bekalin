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

## 2. Pasang di server

Cara cepat (Ubuntu/Debian, sebagai root, tanpa Docker): dari komputer pengembang,

```bash
DEPLOY_HOST=root@179.67.230.109 ./deploy/deploy.sh
ssh root@179.67.230.109 'bash /opt/bekalin/deploy/create-owner.sh'   # kata sandi pemilik diminta lewat prompt
```

`deploy.sh` membangun panel (`npm run build:prod`, basis `/panel/`), mengirim kode, lalu menjalankan
`install-server.sh` di server. Skrip itu idempotent (aman diulang) dan melakukan:

1. memasang nginx, PostgreSQL, Python, dan certbot;
2. membuat pengguna sistem `bekalin`, database `bekalin`, dan `/etc/bekalin/env` dengan rahasia acak
   (`SESSION_SECRET`, kata sandi database) yang tidak pernah ditampilkan atau di-commit;
3. memasang dependensi dari `deploy/requirements.txt` (versi terkunci) dan menjalankan migrasi;
4. memasang layanan systemd `bekalin` (uvicorn di 127.0.0.1:8000) dan konfigurasi nginx;
5. meminta sertifikat HTTPS Let's Encrypt bila DNS `bekalin.hellobolo.id` sudah menunjuk ke server;
6. memasang cadangan harian `pg_dump` ke `/var/backups/bekalin` (14 hari terakhir).

WhatsApp dan pembayaran **mati** di `/etc/bekalin/env` sampai Anda mengisinya (bagian 3 dan 4). Untuk
mengubah, sunting berkas itu lalu `systemctl restart bekalin`; aplikasi menolak mulai bila sebagian terisi.

Tata letak situs: landing publik di `https://bekalin.hellobolo.id/`, panel di `/panel/`, API di `/api/`,
webhook di `/webhooks/`. Endpoint pengembangan (`/dev/*`) mati (404) di produksi.

Pasang manual (tanpa skrip): buat `/etc/bekalin/env` dari `backend/.env.example` dengan
`ENVIRONMENT=production`, `SESSION_SECRET=$(openssl rand -hex 32)`, `COOKIE_SECURE=true`, dan
`DATABASE_URL`; jalankan `alembic upgrade head`; lalu pakai `deploy/bekalin.service` dan
`deploy/nginx-bekalin.conf` sebagai acuan.

## SEO

- Landing publik (`landing/`): judul dan deskripsi dalam batas hasil pencarian, satu `h1`, `lang="id"`,
  canonical, Open Graph dan Twitter card dengan gambar `og.png`, data terstruktur JSON-LD
  (SoftwareApplication, Organization, WebSite, FAQPage yang cocok dengan FAQ yang tampil), `robots.txt`,
  `sitemap.xml`, dan favicon.
- Panel, API, dan webhook **tidak diindeks**: `noindex` di `admin/index.html`, header `X-Robots-Tag` dari
  nginx, dan `Disallow` di `robots.txt`.
- Dijaga tes otomatis (`admin/seo/landing.seo.test.ts`). Setelah situs hidup, daftarkan
  `https://bekalin.hellobolo.id/sitemap.xml` di Google Search Console; itu butuh akun Anda.

## 3. Pasang WhatsApp

1. Di Meta Business Manager, buat aplikasi WhatsApp Business Platform. Catat tiga nilai: **Phone number ID**,
   **access token permanen** (System User), dan **app secret** (App settings > Basic).
2. Buat satu **templat pesan** (kategori *Utility*, bahasa Indonesia) bernama `bekalin_notifikasi`. Meta menolak
   templat yang diawali atau diakhiri variabel, jadi pakai:

   ```text
   Pemberitahuan dari Bekalin: {{1}} Terima kasih.
   ```

   Contoh isi variabel untuk pengajuan: `Pesanan Jum, 11 Des 2026 terkonfirmasi dan ditagih dari saldo.`
   Sistem hanya mengirim satu variabel itu, jadi satu templat cukup untuk semua pesan di luar jendela 24 jam.
3. Di server, jalankan skrip (nilai rahasia diminta lewat prompt tersembunyi, tidak tersimpan di riwayat shell):

   ```bash
   ssh -t root@179.67.230.109 'bash /opt/bekalin/deploy/set-whatsapp.sh'
   ```

   Skrip menyimpan nilai ke `/etc/bekalin/env`, membuat verify token acak, memulai ulang layanan, lalu menguji
   jabat tangan webhook (token benar dijawab, token salah ditolak 403, permintaan tanpa tanda tangan ditolak
   401). Bila ada yang gagal, konfigurasi lama dikembalikan otomatis.
4. Di Meta (WhatsApp > Configuration > Webhook) isi **Callback URL** `https://bekalin.hellobolo.id/webhooks/whatsapp`
   dan **Verify token** yang dicetak skrip, klik *Verify and save*, lalu langganan field `messages`.
5. Tunggu persetujuan templat. Tanpa templat yang disetujui, pesan ke pelanggan di luar jendela 24 jam gagal
   (dicatat di log, tidak membatalkan penagihan).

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
