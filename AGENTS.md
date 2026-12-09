# AGENTS.md: Bekalin

Ikuti aturan di `../../AGENTS.md`. Berkas ini hanya memuat yang khusus untuk produk ini dan tidak boleh bertentangan dengan aturan root.

## Model

Satu pemesan per instalasi, bukan multi-tenant. Penyesuaian oleh pemesan lewat konfigurasi (nama, logo, warna, isi).

## Aturan khusus produk

Belum ada. Tambahkan hanya setelah lingkup produk ditetapkan pemilik; jangan mengarang lingkup atau fitur.

## Struktur kode

- `backend/`: API FastAPI (paket `bekalin_api`), dependensi lewat `uv`, tes `pytest`, lint `ruff`.
- `admin/`: panel admin Vue 3 dengan Vite, tes `vitest`.

Perintah dan prasyarat ada di bagian Getting started pada `README.md`. Buku besar saldo hanya ditambah, tidak pernah diubah.

## Pertanyaan terbuka

(Kosong. Tulis di sini bila ada keputusan produk atau keamanan yang tidak bisa dipastikan.)
