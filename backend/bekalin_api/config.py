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
    scheduler_interval_seconds: int = 900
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
