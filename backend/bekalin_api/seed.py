"""Data contoh untuk pengembangan lokal. Bukan data usaha nyata; jangan dijalankan di produksi."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api.config import get_settings
from bekalin_api.db import get_engine
from bekalin_api.models import Plan

SAMPLE_PLANS = [
    ("sarapan", "Sarapan Harian", "breakfast", 15_000),
    ("bekal", "Bekal Siang", "lunch_box", 20_000),
]


def main() -> None:
    if get_settings().environment != "development":
        raise SystemExit("seed hanya untuk ENVIRONMENT=development")
    with Session(get_engine()) as session:
        for code, name, meal_type, price in SAMPLE_PLANS:
            if session.scalar(select(Plan).where(Plan.code == code)) is None:
                session.add(Plan(code=code, name=name, meal_type=meal_type, daily_price=price))
        session.commit()
    print(f"{len(SAMPLE_PLANS)} paket contoh siap")


if __name__ == "__main__":
    main()
