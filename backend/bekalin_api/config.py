from datetime import time
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Bekalin API"
    environment: str = "development"

    database_url: str = "postgresql+psycopg://bekalin@127.0.0.1:54329/bekalin"

    # Aturan batas jam: pesanan untuk tanggal D ditutup pada jam ini di hari D-1 (zona waktu usaha).
    timezone: str = "Asia/Jakarta"
    cutoff_time: time = time(18, 0)

    # Pembuat pesanan langganan berkala di dalam proses API (idempoten, aman bila ada beberapa proses).
    scheduler_enabled: bool = True
    scheduler_interval_seconds: int = 60
    generation_horizon_days: int = 7

    # Sesi panel admin: cookie bertanda tangan. Wajib diisi (acak, panjang) di luar development.
    session_secret: str = ""
    session_ttl_hours: int = 12
    cookie_secure: bool = False  # isi true di belakang HTTPS
    # Batas top-up per transaksi untuk peran admin; pemilik tidak dibatasi.
    admin_topup_limit: int = 500_000

    # Adaptor WhatsApp: bisa dimatikan lewat konfigurasi. Simulator dipakai bila mati.
    whatsapp_enabled: bool = False
    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    # Templat tunggal berisi satu variabel isi; wajib disetujui Meta untuk pesan di luar jendela 24 jam.
    whatsapp_template_name: str = "bekalin_notifikasi"
    whatsapp_template_language: str = "id"

    # Isi saldo: instruksi transfer ke pelanggan; pembayaran masuk lewat webhook bertanda tangan.
    payment_enabled: bool = False
    payment_webhook_secret: str = ""
    payment_instructions: str = ""  # mis. "BCA 1234567890 a.n. Warung Bu Rina"
    payment_ttl_hours: int = 24
    payment_min: int = 10_000
    payment_max: int = 5_000_000

    # Aturan pengiriman gagal: refund = pesanan dibatalkan dan dikembalikan penuh; charge = tetap ditagih.
    failed_delivery_rule: str = "refund"

    # Referral: hadiah untuk pengajak (dan opsional untuk yang diajak) setelah pengiriman pertama berhasil.
    referral_reward: int = 10_000
    referral_referee_reward: int = 0
    referral_max_per_referrer: int = 20

    # Pengingat: mulai sekian jam sebelum batas jam; saldo rendah dihitung untuk sekian hari ke depan.
    reminder_lead_hours: int = 2
    low_balance_days: int = 3


@lru_cache
def get_settings() -> Settings:
    return Settings()


def production_problems(s: Settings) -> list[str]:
    """Pengaturan yang berbahaya atau tidak lengkap bila ENVIRONMENT bukan development."""
    if s.environment == "development":
        return []
    problems = []
    if len(s.session_secret) < 32:
        problems.append("SESSION_SECRET wajib diisi acak minimal 32 karakter")
    if not s.cookie_secure:
        problems.append("COOKIE_SECURE harus true (panel wajib lewat HTTPS)")
    if s.whatsapp_enabled and not all(
        [s.whatsapp_verify_token, s.whatsapp_app_secret, s.whatsapp_token, s.whatsapp_phone_number_id]
    ):
        problems.append("WHATSAPP_ENABLED=true butuh VERIFY_TOKEN, APP_SECRET, TOKEN, dan PHONE_NUMBER_ID")
    if s.payment_enabled and len(s.payment_webhook_secret) < 16:
        problems.append("PAYMENT_ENABLED=true butuh PAYMENT_WEBHOOK_SECRET minimal 16 karakter")
    if s.payment_enabled and not s.payment_instructions:
        problems.append("PAYMENT_ENABLED=true butuh PAYMENT_INSTRUCTIONS (tujuan transfer untuk pelanggan)")
    if s.failed_delivery_rule not in ("refund", "charge"):
        problems.append("FAILED_DELIVERY_RULE harus refund atau charge")
    return problems
