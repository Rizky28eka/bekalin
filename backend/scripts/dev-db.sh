#!/usr/bin/env bash
# Database PostgreSQL lokal untuk pengembangan dan tes. Port 54329, data di .dev-db/ (di-gitignore).
# Pemakaian: scripts/dev-db.sh start|stop|status
set -euo pipefail
export LC_ALL=C LANG=C
PG_BIN="${PG_BIN:-$(dirname "$(command -v pg_ctl || echo /opt/homebrew/opt/postgresql@17/bin/pg_ctl)")}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/.dev-db"
PORT="${DEV_DB_PORT:-54329}"
case "${1:-}" in
  start)
    [ -d "$DATA" ] || "$PG_BIN/initdb" -D "$DATA" -U bekalin --auth=trust --locale=C --encoding=UTF8 >/dev/null
    "$PG_BIN/pg_ctl" -D "$DATA" -o "-p $PORT -k /tmp -c listen_addresses=127.0.0.1" -l "$DATA/server.log" -w start
    "$PG_BIN/createdb" -h 127.0.0.1 -p "$PORT" -U bekalin bekalin 2>/dev/null || true
    "$PG_BIN/createdb" -h 127.0.0.1 -p "$PORT" -U bekalin bekalin_test 2>/dev/null || true
    echo "postgresql://bekalin@127.0.0.1:$PORT/bekalin"
    ;;
  stop) "$PG_BIN/pg_ctl" -D "$DATA" -m fast stop ;;
  status) "$PG_BIN/pg_ctl" -D "$DATA" status ;;
  *) echo "pemakaian: $0 start|stop|status" >&2; exit 2 ;;
esac
