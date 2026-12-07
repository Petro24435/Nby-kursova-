"""Керування ключами API з командного рядка.

  python manage_keys.py create <ім'я>   створити ключ (показується один раз)
  python manage_keys.py list            список ключів
  python manage_keys.py revoke <ім'я>   видалити ключ
  python manage_keys.py log [N]         останні N записів журналу запитів
"""
import secrets
import sys
from datetime import datetime, timezone

from app.db import db, init_db
from app.security import hash_key

init_db()
cmd = sys.argv[1] if len(sys.argv) > 1 else ""

if cmd == "create" and len(sys.argv) == 3:
    key = secrets.token_urlsafe(32)
    with db() as c:
        c.execute("INSERT INTO api_keys (name, key_hash, created_at) VALUES (?,?,?)",
                  (sys.argv[2], hash_key(key), datetime.now(timezone.utc).isoformat(timespec="seconds")))
    print(f"Ключ для '{sys.argv[2]}' (збережіть, більше його не покажемо):\n{key}")
elif cmd == "list":
    with db() as c:
        for r in c.execute("SELECT id, name, created_at FROM api_keys ORDER BY id"):
            print(r["id"], r["name"], r["created_at"])
elif cmd == "revoke" and len(sys.argv) == 3:
    with db() as c:
        n = c.execute("DELETE FROM api_keys WHERE name = ?", (sys.argv[2],)).rowcount
    print("Видалено" if n else "Такого ключа немає")
elif cmd == "log":
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    with db() as c:
        for r in c.execute("SELECT * FROM request_log ORDER BY id DESC LIMIT ?", (n,)):
            print(r["ts"], r["key_name"] or "-", r["method"], r["path"], r["status"])
else:
    print(__doc__)
