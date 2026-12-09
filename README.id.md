<div align="right">

[English](README.md) · **Bahasa Indonesia**

</div>

# Bekalin: langganan sarapan dan bekal lewat WhatsApp, dengan perkiraan produksi

[![WhatsApp](https://img.shields.io/badge/WhatsApp-25D366?style=flat-square&logo=whatsapp&logoColor=white)](#tech-stack)
[![Vue.js](https://img.shields.io/badge/Vue.js-4FC08D?style=flat-square&logo=vuedotjs&logoColor=white)](#tech-stack)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](#tech-stack)
[![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)](#tech-stack)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)](#tech-stack)
[![Redis](https://img.shields.io/badge/Redis-DC382D?style=flat-square&logo=redis&logoColor=white)](#tech-stack)

Bekalin menjalankan langganan sarapan dan bekal harian dari satu percakapan WhatsApp. Pelanggan memesan, mengubah, melewati, menjeda, dan memeriksa saldo lewat obrolan terpandu. Pada jam batas pesanan, sistem menutup pesanan hari itu, memperkirakan produksi besok, mengubah porsi menjadi daftar belanja bahan, mengelompokkan pengantaran per zona dan slot, dan mengingatkan pelanggan. Pemilik memantau semuanya di panel admin dan dapat menimpa angka otomatis mana pun.

**Bentuk produk:** bot obrolan WhatsApp sebagai antarmuka utama pelanggan, panel admin web untuk pemilik dan dapur, dan layanan perkiraan di backend.

**Tayang:** [bekalin.hellobolo.id](https://bekalin.hellobolo.id) (tahap pilot).

![Laporan Bekalin di layar monitor](docs/images/mockup.jpg)

## Daftar isi

- [Latar belakang](#latar-belakang)
- [Peran dan hak akses](#peran-dan-hak-akses)
- [Fitur](#fitur)
- [Tangkapan layar](#tangkapan-layar)
- [Manfaat](#manfaat)
- [Referensi desain](#referensi-desain)
- [Arsitektur](#arsitektur)
- [Tech stack](#tech-stack)
- [Model data](#model-data)
- [Alur utama](#alur-utama)
- [Keamanan dan keandalan](#keamanan-dan-keandalan)
- [Pengujian](#pengujian)
- [Fase pengembangan](#fase-pengembangan)
- [Penyesuaian](#penyesuaian)
- [Status](#status)
- [Memulai](#memulai)
- [Penulis](#penulis)

## Latar belakang

Pelanggan sarapan dan bekal terbiasa memesan lewat obrolan, tetapi pemilik mencatat semuanya dengan tangan: langganan mingguan, jeda, hari yang dilewati, dan saldo di buku atau riwayat obrolan. Jumlah porsi yang dimasak besok hanya tebakan, sehingga makanan terbuang di hari sepi dan habis di hari ramai. Uang yang masih terutang dan uang yang sudah dibayar di muka tercampur dan memicu perselisihan.

Pelanggan sudah ada di WhatsApp, jadi tidak perlu aplikasi baru. Pesanan berulang yang terjadwal membuat permintaan dapat diperkirakan, dan saldo berbasis buku besar membuat setiap rupiah dapat dijelaskan.

## Peran dan hak akses

Satu pemesan per instalasi, bukan multi-tenant: satu usaha makanan memiliki satu instalasi. Peran adalah kontrol akses di dalam satu usaha itu, ditegakkan di server. Menyembunyikan menu di panel bukan kontrol akses.

| Peran | Siapa | Boleh | Tidak boleh |
| --- | --- | --- | --- |
| **Pemilik** | Pemilik usaha | Semuanya: paket, menu, harga, resep, voucher, penimpaan perkiraan, refund dan koreksi saldo, pengguna, pengaturan, laporan, cadangan | Mengubah atau menghapus entri buku besar atau log audit (koreksi berupa entri baru) |
| **Admin** | Staf yang melayani pelanggan | Melihat dan menjawab percakapan yang diserahkan, mengubah langganan atas nama pelanggan, isi saldo dan refund dalam batas, mengelola zona dan slot pengantaran, melihat laporan tanpa data biaya | Mengubah harga, resep, atau perkiraan, mengubah pengguna dan pengaturan, refund di atas batas tanpa pemilik |
| **Juru masak** | Staf dapur | Melihat daftar produksi besok, porsi per paket dan per tanda alergi, daftar bahan, dan menandai batch selesai dimasak | Melihat nomor telepon atau saldo pelanggan, mengubah pesanan, melihat pendapatan |
| **Kurir** | Staf pengantaran | Melihat rute untuk zona dan slotnya, menandai tiap kotak terantar, gagal, atau dititipkan ke tetangga, dengan alasan | Melihat zona lain, saldo, atau nomor telepon di luar kebutuhan pengantaran, mengubah pesanan |
| **Pelanggan** (WhatsApp, tanpa login) | Siapa pun yang mengirim pesan ke nomor usaha | Memesan, mengubah, melewati, menjeda, melanjutkan, melihat saldo dan riwayat sendiri, mengisi saldo, meminta petugas | Melihat atau mengubah data pelanggan lain; bot hanya bertindak untuk nomor pengirim yang terverifikasi |

Aksi yang memengaruhi uang (refund, koreksi saldo, ubah harga, isi saldo manual) selalu perlu alasan dan ditulis ke log audit: siapa, apa, dan kapan.

## Fitur

**Percakapan pelanggan**
- Menu obrolan terpandu dengan tombol balasan dan daftar: pesan, ubah, lewati, jeda, lanjutkan, saldo, riwayat, alamat, dan bantuan. Setiap keadaan menampilkan pilihan sah berikutnya.
- Pemahaman perintah sederhana untuk frasa alami ("lewati besok", "jeda sampai Senin", "tanpa pedas"), dengan pesan konfirmasi sebelum apa pun yang mengubah uang atau pesanan, dan jalur menu setiap kali pesan tidak dipahami. Setelah dua pesan berturut-turut tidak dipahami, bot menawarkan petugas.
- Penyerahan ke admin manusia atas permintaan, dengan konteks percakapan ikut terbawa; selama percakapan diserahkan bot diam, dan kembali setelah admin menutupnya atau setelah batas waktu.
- Kebijakan WhatsApp dipatuhi: balasan bebas hanya dalam jendela layanan pelanggan 24 jam; di luarnya hanya templat pesan yang disetujui (pengingat, peringatan saldo, pemberitahuan antar) yang dikirim, dan pelanggan yang berhenti menerima pengingat tidak lagi dikirimi.
- Jam tenang: tidak ada pengingat dikirim larut malam atau terlalu pagi, apa pun jadwalnya.
- Pelanggan dapat mendaftar sendiri di obrolan (nama, alamat, zona, alergi) dan admin menyetujui alamat baru di luar zona pengantaran sebelum pesanan pertama.

**Langganan**
- Paket mingguan atau bulanan, hari antar dipilih per pelanggan, jenis hidangan per paket (sarapan, bekal, keduanya), dan varian menu per hari. Perubahan paket berlaku mulai batas pesanan berikutnya, tidak surut.
- Lewati dan jeda hanya sebelum jam batas. Jeda punya tanggal akhir opsional; jeda panjang menampilkan apa yang terjadi pada saldo. Melanjutkan cukup satu pesan.
- Pro-rata saat paket berubah di tengah periode: hari yang tidak terpakai dikreditkan dengan harga harian lama dan hari baru ditagih dengan harga baru, dengan hitungan ditampilkan di konfirmasi.
- Hari libur dan dapur tutup: pemilik menandai hari tutup, pesanan terdampak dilewati dan dikreditkan otomatis, dan pelanggan menerima templat pesan sebelumnya.
- Preferensi dan alergi pelanggan disimpan dan dicocokkan dengan alergen yang dideklarasikan tiap menu; pesanan yang bertentangan diblokir dengan penjelasan, dan daftar juru masak membawa tanda alergi. Sistem tidak pernah menyatakan hidangan aman; ia hanya mencocokkan alergen yang dideklarasikan pemilik.
- Pemilik dapat menetapkan jumlah hari atau porsi minimum per pesanan; pesanan di bawahnya ditolak dengan alasan.

**Saldo dan pembayaran**
- Saldo prabayar disimpan di buku besar berpasangan: setiap pergerakan punya lawan-catatan, sehingga saldo selalu dapat dijelaskan dari entrinya dan buku besar dapat diputar ulang dari awal ke total yang sama.
- Penagihan terjadi pada jam batas untuk porsi hari berikutnya. Bila saldo kurang, pesanan ditahan, pelanggan diperingatkan lewat templat pesan, dan pesanan yang belum dibayar dilepas pada jam batas, bukan diproduksi.
- Isi saldo lewat adaptor pembayaran (misalnya virtual account atau QRIS) dengan callback idempoten: notifikasi pembayaran yang berulang tidak pernah mengkredit dua kali, dan pembayaran yang tidak cocok masuk antrean untuk admin.
- Refund dan pembatalan mengikuti aturan tertulis: hari yang dilewati sebelum jam batas dikreditkan penuh, hari yang dibatalkan setelah produksi dimulai tidak, dan refund seluruh saldo perlu pemilik.
- Voucher, referral, dan poin dengan aturan yang dapat diatur: masa berlaku, belanja minimum, satu kali pakai per pelanggan, batas pemakaian, dan batas yang mencegah pelanggan menumpuk voucher. Hadiah referral hanya diberikan setelah pengantaran berbayar pertama pelanggan yang diajak.
- Peringatan saldo menipis bila sisa hari kurang dari jumlah yang dapat diatur.

**Produksi dan bahan**
- Perkiraan porsi per paket, per jenis hidangan, dan per hari: rata-rata berbobot dengan pola mingguan dan selang kepercayaan, ditambah lewati dan jeda yang sudah diketahui, sehingga perkiraan adalah "pesanan pasti ditambah pembeli dadakan yang diharapkan". Pemilik dapat menimpa angka mana pun dan penimpaan dicatat.
- Penutupan pesanan otomatis pada jam batas; pesanan terlambat ditolak atau dipindah ke hari berikutnya menurut aturan yang diberitahukan kepada pelanggan. Pemilik juga dapat membuka kembali satu hari sebelum produksi dimulai.
- Kebutuhan bahan dari resep per porsi (dengan faktor hasil dan susut), dijumlahkan menjadi daftar belanja besok yang dikelompokkan per pemasok; daftar dapat dibagikan sebagai teks.
- Lembar produksi untuk juru masak berisi porsi per paket, per varian, dan per tanda alergi, serta cara mencatat jumlah yang benar-benar dimasak, yang masuk ke laporan sisa dan perkiraan berikutnya.
- Pengelompokan antar per zona dan slot, dengan lembar rute per kurir dan hasil antar tiap kotak (terantar, gagal, dititipkan ke tetangga, dengan alasan); antar gagal mengikuti aturan pemilik (kredit, jadwal ulang, atau tagih).
- Margin pengaman per paket yang diatur pemilik (misalnya "masak 5 persen lebih banyak di hari Senin"), sehingga perkiraan berupa rekomendasi, bukan perintah.

**Laporan**
- Pendapatan, pelanggan aktif, churn dan perpanjangan, kohort menurut bulan pesanan pertama, porsi terjual dibanding porsi dimasak, sisa per paket, biaya voucher, dan piutang dari pesanan yang ditahan.
- Ringkasan harian untuk pemilik pada jam batas, dan ekspor CSV.
- Tampilan akurasi perkiraan (perkiraan melawan kenyataan, per paket), supaya pemilik tahu apakah angkanya layak dipercaya.

## Tangkapan layar

Diambil dari aplikasi sungguhan dengan database lokal berisi data ilustrasi (nama dan angka bukan data nyata).

| Landing | Masuk | Dasbor |
|---|---|---|
| ![Landing](docs/images/landing.jpg) | ![Masuk](docs/images/sign-in.jpg) | ![Dasbor](docs/images/dashboard.jpg) |

| Lembar produksi | Rute kirim | Laporan |
|---|---|---|
| ![Lembar produksi](docs/images/production.jpg) | ![Rute kirim](docs/images/route.jpg) | ![Laporan](docs/images/reports.jpg) |

| Lembar produksi, tema gelap | Ponsel: dasbor | Ponsel: rute kurir |
|---|---|---|
| ![Lembar produksi, tema gelap](docs/images/production-dark.jpg) | ![Dasbor di ponsel](docs/images/m-dashboard.jpg) | ![Rute kurir di ponsel](docs/images/m-route.jpg) |

## Manfaat

**Untuk pemilik usaha:** produksi mengikuti perkiraan, sisa makanan turun, langganan dan saldo tercatat otomatis, dan setiap rupiah dapat dijelaskan.

**Untuk pelanggan:** mengelola langganan lewat obrolan yang sudah dikenal, tanpa aplikasi baru, dan selalu tahu apa yang akan diantar dan berapa biayanya.

## Referensi desain

Acuan gaya, bukan salinan. Gambar ada di `../../refrensi-design/`.

- `web/dashboard/dashboard-veltrix-business-overview.png`: sidebar gradien teal, sapaan di atas, tiga kartu KPI pastel (teal, biru, merah muda) dengan grafik mini, grafik garis besar dengan penanda tanggal dan tooltip, daftar transaksi dengan nominal hijau dan merah, dan kartu "My Goals" dengan bilah progres.
- Dipakai di beranda pemilik Bekalin: kartu KPI (pelanggan aktif, pendapatan langganan, tingkat perpanjangan), grafik perkiraan produksi dengan tooltip per hari, dan bilah progres untuk target porsi mingguan.

## Arsitektur

```mermaid
flowchart LR
    A["Pelanggan (WhatsApp)"] <--> B["WhatsApp Cloud API"] <--> C["FastAPI"] --> D[("PostgreSQL")]
    C --> E["Worker Dramatiq<br/>tutup pesanan, pengingat, penagihan"]
    E --- R[("Redis")]
    C --> F["Perkiraan<br/>statsmodels"]
    G["Panel admin (Vue)"] --> C
    C -. "adaptor" .-> H["Penyedia pembayaran"]
```

## Tech stack

Pelanggan memakai WhatsApp, jadi antarmuka utamanya percakapan, bukan halaman web. Perkiraan dan buku besar butuh pustaka numerik yang matang dan transaksi ketat. Pemilik hanya butuh panel admin web yang sederhana.

| Lapisan | Teknologi | Alasan |
| --- | --- | --- |
| Antarmuka pelanggan | WhatsApp Cloud API (bot obrolan) | Pelanggan sudah ada di WhatsApp; tanpa aplikasi baru. |
| Panel admin | Vue 3 dengan Vite | Cukup untuk tabel, formulir, dan grafik pemilik, dengan build cepat. |
| Backend | Python (FastAPI) | Ekosistem perkiraan dan data yang matang, dan model bertipe untuk memvalidasi setiap muatan webhook. |
| Perkiraan | statsmodels | Model deret waktu dengan selang kepercayaan yang mudah dijelaskan kepada pemilik. |
| Database | PostgreSQL, satu database per pemesan | Buku besar saldo butuh transaksi dan batasan yang ketat. Bukan multi-tenant. |
| Tugas terjadwal | Redis dengan Dramatiq | Penutupan jam batas, pengingat, dan penagihan terjadwal dengan percobaan ulang. |
| Integrasi | Pembayaran dan WhatsApp lewat adaptor | Dapat dimatikan lewat konfigurasi. |
| Mutu | pytest, ruff, vitest, vue-tsc | Satu perintah per bagian, dijalankan di CI. |

## Model data

User, Customer, Address, Zone, DeliverySlot, Conversation, Message, HandoverSession, Plan, MenuItem, Allergen, Subscription, SubscriptionPause, ClosedDay, Order, OrderLine, Balance, BalanceEntry, TopUp, PaymentEvent, Voucher, VoucherRedemption, Referral, Recipe, Ingredient, ProductionForecast, ForecastOverride, ProductionRun, DeliveryRun, DeliveryResult, MessageTemplate, AuditLog.

## Alur utama

- **Percakapan:** pesan masuk diverifikasi dan dideduplikasi, maksud dikenali (pesan, lewati, jeda, lanjut, saldo, isi saldo, petugas), aturan jam batas dan saldo divalidasi, konfirmasi diminta, lalu pesanan atau perubahan ditulis.
- **Langganan:** `aktif`, `dijeda`, `berhenti`; jeda dapat punya tanggal akhir dan lanjut otomatis.
- **Pesanan:** `baru`, `ditahan` (saldo kurang), `ditutup` (jam batas), `diproduksi`, `terantar`, `selesai`; cabang `dilewati`, `dibatalkan`, `antar gagal`.
- **Tugas jam batas:** pada jam batas, tagih saldo, lepas pesanan yang belum dibayar, tutup hari, hitung perkiraan dan daftar bahan, lalu terbitkan lembar produksi dan rute.
- **Isi saldo:** permintaan pembayaran dibuat, callback penyedia diverifikasi dan diterapkan sekali, dan buku besar mendapat entri kredit; callback yang tidak cocok masuk antrean admin.
- **Serah terima:** pelanggan meminta orang, bot berhenti menjawab, admin membalas, dan bot lanjut setelah admin menutup sesi.
- **Perkiraan:** riwayat, lewati, dan jeda masuk, perkiraan dengan selang keluar, pemilik boleh menimpa, dan jumlah yang benar-benar dimasak dicatat untuk putaran berikutnya.

## Keamanan dan keandalan

- Pesan webhook masuk diverifikasi tanda tangannya dan diproses idempoten per id pesan, sehingga webhook yang dikirim ulang tidak pernah menggandakan pesanan.
- Nomor telepon pelanggan adalah data pribadi; tidak dikirim ke layanan luar selain WhatsApp dan penyedia pembayaran, dan tidak pernah ke layanan AI tier gratis.
- Buku besar saldo tidak dapat diubah, hanya dikoreksi dengan entri baru, dan setiap koreksi punya alasan dan pelaku.
- Otorisasi diperiksa di server untuk setiap permintaan panel; peran berasal dari server, bukan dari panel.
- Uang disimpan sebagai rupiah bilangan bulat, tidak pernah floating point.
- Tugas jam batas dan penagihan idempoten: menjalankannya dua kali tidak menagih dua kali, dan tugas yang berhenti di tengah dilanjutkan dengan aman.
- Bot punya jalur tanpa AI untuk segalanya; bila pemahaman bahasa alami mati atau gagal, menu tetap berfungsi.
- Cadangan terenkripsi harian dengan retensi dan pemulihan yang benar-benar diuji.

## Pengujian

- Tes unit untuk aturan jam batas (termasuk semenit sebelum dan sesudah), pro-rata saat paket berubah, aturan voucher, dan penagihan saldo.
- Tes berbasis properti untuk buku besar: total debit sama dengan total kredit, dan memutar ulang entri dalam urutan apa pun memberi saldo yang sama.
- Tes percakapan dengan skenario bertahap (pesan, lewati setelah jam batas, jeda dengan tanggal akhir, pesan tidak dipahami, serah terima dan kembali).
- Tes webhook: tanda tangan buruk ditolak, id pesan ganda diabaikan, dan callback untuk pembayaran tak dikenal diantrekan.
- Tes tugas: tugas jam batas dijalankan dua kali, dan crash di tengah penagihan.
- Evaluasi perkiraan pada data riwayat yang ditahan, dengan ukuran galat yang dinyatakan dan dibandingkan dengan baseline naif.
- Tes hak akses untuk setiap peran terhadap setiap endpoint panel.
- Tes pemulihan cadangan database.

## Fase pengembangan

1. Percakapan pemesanan dan saldo.
2. Langganan, lewati, dan jeda.
3. Produksi, bahan, dan perkiraan.
4. Voucher, referral, dan laporan.

## Penyesuaian

Nama usaha, logo, dan warna aksen; paket, menu, harga, dan daftar alergen; jam batas dan aturan pesanan terlambat; zona, slot, dan ongkos antar; aturan voucher dan referral; ambang saldo menipis; jam pengingat dan jam tenang; margin pengaman perkiraan; serta teks percakapan dan templat pesan, semuanya lewat konfigurasi.

## Status

Fase 1 sampai 3 (inti, langganan dan jeda, produksi dan peramalan) sudah dikerjakan beserta panel admin, dicakup 329 tes backend, 94 tes unit panel, dan 11 tes browser:

**Backend**
- Skema PostgreSQL dengan migrasi Alembic; buku besar hanya bisa ditambah dan diseimbangkan saat commit oleh trigger database, bukan hanya oleh kode aplikasi.
- Buku besar saldo double-entry dengan top-up, penagihan, dan refund yang idempoten, plus tes properti yang memutar ulang urutan operasi apa pun ke saldo yang sama.
- Pesanan dengan aturan batas jam: harga dikunci saat memesan, satu pesanan aktif per pelanggan, paket, dan hari, penagihan saat batas jam, dan pesanan yang belum terbayar dilepas, bukan diproduksi.
- Mesin percakapan terpandu (daftar, pesan, lewati, saldo, riwayat, serah ke admin, berhenti pengingat) dengan konfirmasi sebelum apa pun yang mengubah pesanan.
- Adaptor WhatsApp Cloud API (jabat tangan webhook, cek tanda tangan, de-duplikasi kiriman ulang, kirim) yang mati secara bawaan, dan simulator untuk pengembangan.
- Login panel sungguhan: hash kata sandi scrypt, cookie sesi bertanda tangan `HttpOnly` `SameSite=Strict`, header permintaan wajib terhadap permintaan lintas situs, penguncian setelah lima kali gagal login, pencabutan sesi saat keluar, dan peran yang ditegakkan di server. Pemilik pertama dibuat dari baris perintah, sehingga instalasi baru tidak buntu.

**Langganan, lewati, dan jeda** (Fase 2)
- Pelanggan berlangganan lewat chat (`BUAT LANGGANAN`): paket, hari kirim (`senin-jumat`, `sen,rab,jum`, `setiap hari`), dan porsi per hari. Sistem membuat pesanan harian 7 hari ke depan, sehingga pelanggan masih sempat melihat dan melewati tiap pesanan sebelum batas jamnya. Pembayaran tetap per hari dari saldo prabayar saat batas jam, jadi prorata tidak diperlukan: hari yang tidak dikirim tidak pernah ditagih.
- `SKIP BESOK` melewati satu hari dan diingat (tidak dibuat ulang). `JEDA` menjeda sampai tanggal tertentu (hari itu dikirim lagi) atau tanpa batas; `LANJUT` melanjutkan dengan satu pesan; `BERHENTI LANGGANAN` berhenti permanen. Jeda dan berhenti meminta konfirmasi, dan apa pun yang batas jamnya sudah lewat tidak diubah atau dibatalkan.
- Perubahan jumlah, hari, atau paket berlaku mulai batas jam berikutnya; hari yang sudah ditagih tetap dengan nilai lamanya.
- Hari libur dapur: pemilik menutup satu hari, pesanan belum bayar hari itu dibatalkan, yang sudah ditagih dikembalikan penuh, pesanan langganan tidak dibuat untuk hari itu, dan setiap pelanggan terdampak menerima pesan WhatsApp berisi alasan dan pengembalian. Membuka kembali memulihkan pesanan langganan.
- Penjadwal di dalam proses API (idempoten, aman dengan beberapa proses) menjaga jendela 7 hari tetap terisi dan, tiap menit, menagih semua hari yang batas jamnya sudah lewat, termasuk hari yang terlewat saat layanan mati. Penagihan di-commit lebih dulu dan pesan ke pelanggan dikirim sesudahnya, sehingga kegagalan WhatsApp tidak membatalkan tagihan; log audit mencatat pelakunya sebagai `sistem`. Tombol di panel tetap ada sebagai cadangan manual.

**Produksi dan peramalan** (Fase 3)
- Bahan (satuan `g`, `ml`, atau `pcs`, pemasok, stok) dan resep per paket: takaran per porsi ditambah persentase susut. Takaran berupa bilangan bulat dalam satuan bahan, sehingga tidak ada pembulatan ganda.
- Perkiraan porsi per paket dan hari: pesanan yang sudah pasti ditambah rata-rata berbobot (bobot 4, 3, 2, 1) pemesan langsung (bukan dari langganan) pada hari yang sama di empat pekan terakhir, dengan rentang dari yang terendah sampai tertinggi dari pekan-pekan itu. Hari dapur tutup tidak ikut dihitung, dan pesanan langganan tidak pernah dihitung sebagai pemesan langsung, sehingga tidak terhitung dua kali.
- Margin aman per paket (dibulatkan ke atas). Pemilik bisa menimpa angka hari mana pun dengan alasan yang dicatat; koreksi tidak bisa di bawah pesanan yang sudah pasti, yang selalu dimasak.
- Lembar produksi harian: perkiraan, target, dan yang benar-benar dimasak, kebutuhan bahan (termasuk susut) terhadap stok, dan daftar belanja per pemasok yang bisa disalin sebagai teks. Mencatat hasil masak memotong stok; bila stok kurang, stok dibatasi nol dan jumlah yang kurang dilaporkan serta diaudit. Mencatat ulang hanya menyesuaikan selisihnya.
- Hitung ulang stok oleh pemilik atau juru masak selalu disertai alasan dan diaudit.

**Pengingat dan jendela 24 jam** (Fase 4)
- Mulai `REMINDER_LEAD_HOURS` (bawaan 2) jam sebelum batas jam besok, penjadwal mengirim satu pengingat per pelanggan per hari: **mendesak** bila saldo tidak menutup pesanan besok ("isi saldo sebelum 18.00 atau pesanan dilepas"), atau **rendah** bila besok tertutup tetapi saldo habis dalam `LOW_BALANCE_DAYS` (bawaan 3) hari ke depan. Pelanggan yang berhenti pengingat tidak dikirimi, catatan kirim mencegah ganda antarproses dan antarmulai ulang, dan kirim yang gagal diulang pada putaran berikutnya.
- Semua pesan ke pelanggan (pengingat dan hasil penagihan) lewat satu tempat yang mengikuti aturan WhatsApp: teks bebas dalam 24 jam sejak pesan terakhir pelanggan, selain itu satu templat yang disetujui (`WHATSAPP_TEMPLATE_NAME`, satu variabel isi) berisi teks yang sama.
- Templat harus dibuat dan disetujui di Meta Business Manager sebelum dipakai sungguhan; ini baru diuji terhadap Graph API tiruan.

**Pembayaran** (Fase 5)
- Pelanggan meminta isi saldo lewat chat (menu 8 atau `ISI SALDO`, nominal seperti `50000` atau `50rb`). Sistem membuat permintaan `pending` dengan kode referensi unik (`BKL…`), batas waktu, dan instruksi transfer dari `PAYMENT_INSTRUCTIONS`.
- Pembayaran masuk ke `POST /webhooks/payment`, bertanda tangan HMAC-SHA256 dari badan permintaan di `X-Signature` (`PAYMENT_WEBHOOK_SECRET`; mati kecuali `PAYMENT_ENABLED`). Kode dan jumlah yang cocok menambah saldo lewat buku besar dan memberi tahu pelanggan.
- Idempoten: id kejadian penyedia unik dan kunci idempotensi buku besar diturunkan darinya, sehingga callback berulang atau bersamaan tidak pernah mengkredit dua kali (pembayaran terlambat setelah permintaan kedaluwarsa tetap dikreditkan).
- Yang meragukan tidak dikreditkan otomatis: kode tidak dikenal, jumlah beda, atau pembayaran kedua untuk kode yang sudah dibayar masuk **antrean tak cocok**. Di panel, admin mencocokkannya ke pelanggan (di atas `ADMIN_TOPUP_LIMIT` hanya pemilik) atau menutupnya dengan alasan (mis. dikembalikan ke pengirim). Setiap keputusan diaudit.
- Ini kontrak adaptor, bukan integrasi gerbang: memetakan penyedia tertentu (virtual account, QRIS) ke isi webhook dan skema tanda tangannya belum dikerjakan, dan belum ada uji dengan penyedia atau bank sungguhan.

**Manajemen pengguna** (khusus pemilik)
- Membuat pengguna panel, mengubah peran, menonaktifkan atau mengaktifkan kembali, menyetel kata sandi baru, membuka akun yang terkunci, dan mengeluarkan pengguna dari semua perangkat. Pemilik pertama tetap dibuat dari baris perintah.
- Perubahan peran atau status, setel ulang kata sandi, dan keluarkan langsung mencabut sesi pengguna itu yang sedang berjalan. Setel ulang kata sandi juga membuka kunci. Kata sandi tidak pernah masuk log audit.
- Pengaman: pemilik tidak bisa menurunkan atau menonaktifkan akunnya sendiri, dan pemilik aktif terakhir tidak bisa dicopot, sehingga instalasi tidak bisa mengunci dirinya sendiri.

**Laporan** (pemilik dan admin)
- Untuk rentang tanggal (sampai 92 hari, bawaan 14 hari terakhir): pendapatan, porsi terjual, pelanggan aktif dan baru, langganan aktif dan yang berhenti dalam rentang, piutang dari pesanan yang ditahan, dan grafik pendapatan harian.
- Porsi terjual terhadap porsi dimasak per paket, dengan sisa masakan (dimasak dikurangi terjual, tidak pernah negatif) dan persentasenya, hanya untuk hari yang hasil masaknya dicatat juru masak.
- Akurasi perkiraan: target perkiraan disimpan saat hasil masak pertama dicatat, sehingga tiap hari bisa dibandingkan dengan yang benar-benar terjual (selisih rata-rata, kecenderungan terlalu banyak atau kurang, dan persentase).
- Hanya pesanan terkonfirmasi (sudah ditagih) yang dihitung terjual. Unduhan CSV tabel harian tersedia. Belum ada data biaya di sistem, jadi ini laporan pendapatan dan jumlah, bukan laba; kohort bulan pesanan pertama belum dibuat (biaya promo sudah ada).

**Rute pengiriman** (Fase 8)
- Zona dan jadwal kirim, dikelola pemilik atau admin; tiap pelanggan ditempatkan ke zona, jadwal, dan alamat di halaman detailnya.
- Lembar rute satu hari memuat semua pesanan yang sudah ditagih, dikelompokkan menurut jadwal lalu zona, dengan nama, alamat, tautan telepon, dan isi kotak. Kurir menandai tiap kotak **terkirim**, **dititipkan ke tetangga**, atau **gagal** (alasan wajib).
- Pengiriman gagal mengikuti aturan pemilik `FAILED_DELIVERY_RULE`: `refund` (bawaan) membatalkan pesanan dan mengembalikan seluruh jumlahnya lewat buku besar, sekali saja; `charge` tetap menagih. Pelanggan diberi tahu lewat pesan, dan hasil gagal bersifat final karena uangnya mungkin sudah bergerak. Hasil terkirim masih bisa dikoreksi menjadi gagal.
- Pesanan yang tidak ditagih (dilepas, dilewati, dibatalkan) tidak pernah muncul di rute.

**Voucher dan referral** (Fase 9)
- Voucher memberi saldo gratis saat pelanggan mengisi saldo, berupa nominal tetap atau persen dengan bonus maksimal. Harga pesanan tidak berubah, sehingga harga yang dikunci saat memesan tidak terganggu, dan biayanya masuk ke akun buku besar `promo` tersendiri.
- Aturan ditegakkan di server dan oleh kunci database: masa berlaku, minimal isi saldo, kuota total pemakaian, satu kali per pelanggan, dan satu voucher per isi saldo (tidak ditumpuk). Voucher dicek saat permintaan dibuat dan dicek lagi saat uangnya masuk; bila sudah tidak berlaku saat itu, saldo tetap bertambah tanpa bonus. Callback pembayaran yang berulang tidak pernah memberi bonus kedua.
- Di chat, `ISI SALDO` menanyakan kode voucher hanya bila ada voucher aktif.
- Referral: menu 9 menampilkan kode pelanggan; pelanggan baru mengetik `REFERRAL <kode>` sebelum pesanan pertamanya dibayar. Hadiah (`REFERRAL_REWARD`, opsional juga untuk temannya) cair hanya saat kiriman pertama teman dicatat terkirim, sekali per teman, maksimal `REFERRAL_MAX_PER_REFERRER` hadiah per orang. Kode sendiri dan kode kedua ditolak, dan pengajak diberi tahu lewat pesan.
- Pemilik membuat dan mengaktifkan voucher; admin hanya melihat. Laporan memuat biaya promo untuk rentang tanggalnya.

**Alergi dan varian** (Fase 10)
- Daftar tetap alergen umum (telur, susu, kacang tanah, kacang pohon, kedelai, gandum, ikan, udang dan kerang, wijen). Pemilik menandai tiap bahan; alergen paket adalah gabungan dari resepnya, tampil di kartu resep dan lembar produksi.
- Pelanggan mencatat alergi di chat (`ALERGI telur, kacang`, `ALERGI TIDAK ADA`, atau menu 10) atau admin mengaturnya di halaman pelanggan. Teks bebas dipetakan ke daftar (mis. "tahu" ke kedelai, "terigu" ke gandum); kata yang tidak dikenal ditolak, bukan ditebak.
- Pelanggan beralergi tidak bisa memesan atau berlangganan paket yang mengandungnya lewat chat; mereka diberi tahu alasannya dan ditawari admin. Ini alat bantu, bukan jaminan medis: bahan yang belum ditandai tidak akan terdeteksi.
- Varian paket (mis. "Tanpa pedas", "Porsi besar") dikelola pemilik. Bila paket punya varian aktif, chat menanyakan pilihannya saat memesan atau berlangganan, pilihan itu terbawa ke tiap pesanan harian, dan tampil di "pesanan saya", label rute, dan lembar produksi.
- Lembar produksi merinci porsi per varian dan menghitung porsi untuk penerima beralergi per alergen, tanpa nama pelanggan. Bila resep berubah setelah pesanan dibuat dan kini bentrok dengan pesanan pelanggan beralergi, muncul peringatan berapa porsi yang harus dipisahkan dan dicek dengan admin.
- Varian memakai resep dan harga paketnya; resep per varian belum dibuat.

**Masa mingguan dan bulanan** (Fase 11)
- Langganan bersifat fleksibel (tanpa masa, harga normal) atau bermasa mingguan (7 hari) atau bulanan (satu bulan kalender). Pemilik mengatur diskon mingguan dan bulanan per paket; chat menawarkan pilihan masa hanya untuk paket yang punya diskon.
- Diskon dikunci per masa: pesanan untuk masa itu memakai harga diskon (dibulatkan ke bawah ke rupiah penuh), dan pesanan yang sudah dibuat tidak berubah saat pemilik mengubah diskon. Saat masa habis dan perpanjangan otomatis menyala, masa berikutnya mulai keesokan harinya dan membaca diskon paket saat itu; bila perpanjangan mati, pesanan berhenti di akhir masa dan langganan berakhir.
- Ganti paket memakai diskon paket baru mulai batas jam berikutnya. Prorata tetap tidak diperlukan karena pembayaran per hari terkirim dari saldo prabayar.
- Pesan konfirmasi menampilkan harga diskon, akhir masa, dan cara berhenti. Panel menampilkan masa, diskon, dan status perpanjangan, dan admin bisa mematikan perpanjangan otomatis.

**Tema:** panel, halaman masuk, dan landing masing-masing punya palet terang dan gelap. Secara bawaan mengikuti pengaturan perangkat; sebuah tombol berganti Otomatis, Terang, dan Gelap, dan pilihannya diingat di perangkat itu serta dipakai bersama oleh landing dan panel.

**Panel admin** (`admin/`, Vue 3)
- Dasbor (porsi besok dan grafik 7 hari, jumlah pelanggan, total saldo, batas jam berikutnya, percakapan yang menunggu manusia, langganan aktif dan dijeda), pelanggan dengan pencarian dan halaman detail (saldo, buku besar, pesanan), formulir top-up dengan langkah konfirmasi dan kunci idempotensi yang aman diulang, pesanan per hari dan status dengan penjalanan batas jam yang dikonfirmasi, percakapan yang diserahkan, langganan (jeda, lanjut, berhenti, dan ubah, dengan konfirmasi), hari libur dapur (pemilik menutup dan membuka, admin melihat), paket (pemilik mengubah, admin hanya melihat), produksi (perkiraan, koreksi pemilik, juru masak mencatat hasil, daftar belanja), bahan dan resep, voucher dan referral, rute kirim dan zona, laporan, pengguna (khusus pemilik), dan log audit khusus pemilik.
- Tema terang dan gelap, gaya fokus papan ketik, dan tata letak yang berfungsi di ponsel.
- Aksi yang menyentuh uang selalu meminta konfirmasi, dan log audit mencatat siapa melakukan apa.

**Peran di panel:** pemilik (semuanya) dan admin (pelanggan, top-up sampai `ADMIN_TOPUP_LIMIT`, pesanan, batas jam, percakapan; paket, resep, dan perkiraan 7 hari hanya baca; tanpa log audit). Juru masak hanya melihat lembar produksi dan bahan, mencatat hasil dan stok, dan tidak mendapat data pelanggan, saldo, atau pendapatan (ditegakkan oleh API, dan menu panel hanya menampilkan halaman dapur). Kurir hanya melihat lembar rute dan mencatat hasil pengiriman (API tidak memberinya daftar pelanggan, saldo, pesanan, atau pendapatan).

Belum ada: pemetaan gerbang pembayaran sungguhan (virtual account, QRIS), pengingat berakhirnya masa langganan ke pelanggan, aturan minimum pesanan, pesan pemberitahuan pengiriman, resep per varian, poin, Redis dan Dramatiq (penjadwal berjalan di proses API), dan pengujian dengan nomor WhatsApp sungguhan. Tes browser (Playwright, Chrome sungguhan terhadap API sungguhan dan database sementara berakhiran `_e2e`) mencakup login, peran, isi saldo, koreksi produksi, rute kurir, dan laporan; layar lain diperiksa manual.

## Memulai

### Prasyarat

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Node.js 24+ and npm
- PostgreSQL 16+ (`backend/scripts/dev-db.sh` menjalankan klaster lokal pribadi di port 54329 dan tidak menyentuh PostgreSQL lain di mesin Anda)
- Redis belum diperlukan

### 1. Backend (API)

```bash
cd backend
uv venv .venv
VIRTUAL_ENV=.venv uv sync --active
scripts/dev-db.sh start                       # PostgreSQL lokal, data di .dev-db/ (di-gitignore)
cp .env.example .env
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m bekalin_api.seed          # dua paket contoh, hanya pengembangan
.venv/bin/python -m bekalin_api.create_user --username <name> --role owner   # meminta kata sandi (minimal 10 karakter)
.venv/bin/uvicorn bekalin_api.main:app --reload   # http://127.0.0.1:8000  (kesehatan: /health)
```

Di development, `SESSION_SECRET` kosong memakai rahasia sekali pakai per proses (sesi berakhir saat server dimulai ulang). Di luar development server menolak menandatangani sesi sampai `SESSION_SECRET` diisi nilai acak panjang, dan `COOKIE_SECURE=true` perlu diisi di belakang HTTPS.

Berbicara dengan bot tanpa WhatsApp lewat simulator (hanya pengembangan):

```bash
curl -s -X POST localhost:8000/dev/simulate -H 'content-type: application/json' \
  -d '{"phone":"6281234500001","text":"halo"}'
```

Untuk memakai WhatsApp Cloud API sungguhan, isi `WHATSAPP_ENABLED=true` dan nilai `WHATSAPP_*` di `.env`, lalu arahkan webhook Meta ke `/webhooks/whatsapp`. Ini belum diuji dengan nomor sungguhan.

### 2. Panel admin

```bash
cd admin
npm install
npm run dev                # http://localhost:5173, /api diteruskan ke port 8000
```

Masuk dengan pengguna yang Anda buat. Isi `API_PROXY_TARGET` untuk mengarahkan proxy pengembangan ke alamat API lain.

### Tes

```bash
cd backend && scripts/dev-db.sh start && .venv/bin/ruff check . && .venv/bin/pytest
cd admin && npm test && npm run build
cd admin && npm run e2e   # tes browser; butuh Google Chrome dan PostgreSQL lokal (dev-db.sh)
```

Tes backend membuat ulang skema di database `bekalin_test` (isi `TEST_DATABASE_URL` untuk memakai yang lain).

### Penerapan

Bangun panel dengan `npm run build` dan sajikan `admin/dist` sebagai berkas statis dari origin yang sama dengan API (cookie sesi `SameSite=Strict`); jalankan API di belakang reverse proxy dengan PostgreSQL dan, nanti, Redis. Kontainerisasi dibuat manual di VPS dan bukan bagian repositori ini.

## Pemasangan

Pemasangan tanpa Docker (nginx, PostgreSQL, systemd, Let's Encrypt, cadangan harian) dan landing publik ber-SEO ada di `deploy/` dan `landing/`; lihat `docs/PILOT.md`. Panel dilayani di `/panel/` dan tidak pernah diindeks.

## Penulis

**Rizky Eka Haryadi**  
[GitHub](https://github.com/Rizky28eka) · [LinkedIn](https://www.linkedin.com/in/rizky28eka/) · [Portfolio](https://heyeka.io)
