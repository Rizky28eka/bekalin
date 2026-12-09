"""Buat pengguna panel dari baris perintah. Jalan keluar untuk pemilik pertama di instalasi baru.

Contoh: python -m bekalin_api.create_user --username rina --role owner
Kata sandi diminta lewat prompt (tidak ditaruh di argumen atau riwayat shell).
"""

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api import auth
from bekalin_api.db import get_engine
from bekalin_api.models import User


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Buat pengguna panel Bekalin")
    parser.add_argument("--username", required=True)
    parser.add_argument("--role", required=True, choices=auth.ROLES)
    args = parser.parse_args(argv)
    username = args.username.strip().lower()
    if not 3 <= len(username) <= 40:
        print("nama pengguna 3 sampai 40 karakter", file=sys.stderr)
        return 2
    password = getpass.getpass("Kata sandi: ")
    if password != getpass.getpass("Ulangi kata sandi: "):
        print("kata sandi tidak sama", file=sys.stderr)
        return 2
    try:
        password_hash = auth.hash_password(password)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    with Session(get_engine()) as session:
        if session.scalar(select(User).where(User.username == username)):
            print("nama pengguna sudah ada", file=sys.stderr)
            return 1
        session.add(User(username=username, password_hash=password_hash, role=args.role))
        session.commit()
    print(f"pengguna {username} ({args.role}) dibuat")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
