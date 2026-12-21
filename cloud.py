"""PostgreSQL storage for a single shared Render workspace."""
import os
import psycopg
from psycopg.rows import dict_row
from werkzeug.security import generate_password_hash


class Postgres:
    def __init__(self, url):
        self.conn = psycopg.connect(url, row_factory=dict_row, connect_timeout=10)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, value, traceback):
        if exc_type:
            self.conn.rollback()
        else:
            self.commit()

    def commit(self):
        self.conn.commit()

    def close(self):
        self.conn.close()

    def executescript(self, schema):
        self.execute("BEGIN IMMEDIATE")
        schema = schema.replace(" id INTEGER PRIMARY KEY,", " id SERIAL PRIMARY KEY,")
        self.conn.execute(schema.replace("content BLOB", "content BYTEA"))
        if not self.conn.execute("SELECT 1 FROM account").fetchone():
            password = os.environ.get("SATYAKHOJ_PASSWORD", "")
            if not 12 <= len(password) <= 256 or not password.strip():
                raise RuntimeError("Set SATYAKHOJ_PASSWORD to 12–256 characters before first launch.")
            self.conn.execute("INSERT INTO account(id,username,password_hash) VALUES(1,%s,%s)",
                              ("Investigator", generate_password_hash(password, method="scrypt")))

    def execute(self, sql, args=()):
        # Only application SQL uses placeholders. Values always travel separately.
        if sql == "BEGIN IMMEDIATE":
            return self.conn.execute("SELECT pg_advisory_xact_lock(8792)")
        if sql == "BEGIN":
            # Finish the session lookup before taking a stable case snapshot.
            self.commit()
            return self.conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        return self.conn.execute(sql.replace("?", "%s"), args)

    def executemany(self, sql, args):
        with self.conn.cursor() as cursor:
            cursor.executemany(sql.replace("?", "%s"), args)
