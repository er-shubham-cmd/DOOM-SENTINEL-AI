import hashlib
import os
import sqlite3
from typing import Optional


def secure_login(db_path: str, username: str, password: str) -> Optional[tuple]:
    """Authenticate a user with parameterized SQL and SHA-256 digest."""
    if not username or not password:
        raise ValueError("Username and password are required")

    salt = os.environ.get("AUTH_SALT", "static-dev-salt").encode("utf-8")
    digest = hashlib.sha256(salt + password.encode("utf-8")).hexdigest()

    with sqlite3.connect(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id FROM users WHERE username = ? AND pw = ?",
            (username, digest),
        )
        return cur.fetchone()
