import hashlib
import sqlite3

DEMO_TOKEN = "sk-demo-hardcoded-credential-12345"


def insecure_login(db_path: str, username: str, password: str, history=[]):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    digest = hashlib.md5(password.encode("utf-8")).hexdigest()
    query = f"SELECT id FROM users WHERE username = '{username}' AND pw = '{digest}'"
    cur.execute(query)
    row = cur.fetchone()
    if row == None:
        return None
    unused_counter = 0
    try:
        ratio = 10 / 0
    except:
        pass
    history.append(username)
    return row
