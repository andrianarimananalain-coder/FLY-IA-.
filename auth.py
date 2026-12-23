import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from pathlib import Path


SESSION_DURATION_SECONDS = 30 * 24 * 60 * 60
PASSWORD_SCRYPT_N = 1 << 14
EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
_DUMMY_SALT = b"oryndelle-ai-auth!"


class AccountExistsError(Exception):
    pass


class AccountStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS account_sessions (
                    token_hash TEXT PRIMARY KEY,
                    account_id INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    FOREIGN KEY(account_id) REFERENCES accounts(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS account_sessions_expiry
                ON account_sessions(expires_at);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_path)

    @staticmethod
    def _validate_email(email: str) -> str:
        normalized = email.strip().lower()
        if len(normalized) > 254 or not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("Adresse e-mail invalide.")
        return normalized

    @staticmethod
    def _password_hash(password: str, salt: bytes) -> bytes:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=PASSWORD_SCRYPT_N,
            r=8,
            p=1,
            dklen=64,
        )

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("ascii")).hexdigest()

    def _create_session(self, connection: sqlite3.Connection, account_id: int) -> str:
        token = secrets.token_urlsafe(32)
        connection.execute(
            "INSERT INTO account_sessions(token_hash, account_id, expires_at) VALUES (?, ?, ?)",
            (self._token_hash(token), account_id, int(time.time()) + SESSION_DURATION_SECONDS),
        )
        return token

    def register(self, email: str, password: str) -> tuple[dict[str, str], str]:
        normalized_email = self._validate_email(email)
        if not 12 <= len(password) <= 256:
            raise ValueError("Le mot de passe doit contenir entre 12 et 256 caractères.")

        salt = secrets.token_bytes(16)
        password_hash = self._password_hash(password, salt)
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "INSERT INTO accounts(email, password_salt, password_hash) VALUES (?, ?, ?)",
                    (normalized_email, salt, password_hash),
                )
                account_id = cursor.lastrowid
                token = self._create_session(connection, account_id)
        except sqlite3.IntegrityError as error:
            raise AccountExistsError from error
        return {"id": str(account_id), "email": normalized_email}, token

    def authenticate(self, email: str, password: str) -> tuple[dict[str, str], str] | None:
        normalized_email = self._validate_email(email)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id, email, password_salt, password_hash FROM accounts WHERE email = ?",
                (normalized_email,),
            ).fetchone()
            salt = row[2] if row else _DUMMY_SALT
            expected_hash = row[3] if row else bytes(64)
            actual_hash = self._password_hash(password, salt)
            if not row or not hmac.compare_digest(actual_hash, expected_hash):
                return None

            connection.execute("DELETE FROM account_sessions WHERE expires_at <= ?", (int(time.time()),))
            token = self._create_session(connection, row[0])
        return {"id": str(row[0]), "email": row[1]}, token

    def get_session(self, token: str | None) -> dict[str, str] | None:
        if not token:
            return None
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT accounts.id, accounts.email
                FROM account_sessions
                JOIN accounts ON accounts.id = account_sessions.account_id
                WHERE account_sessions.token_hash = ? AND account_sessions.expires_at > ?
                """,
                (self._token_hash(token), int(time.time())),
            ).fetchone()
        if not row:
            return None
        return {"id": str(row[0]), "email": row[1]}

    def delete_session(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM account_sessions WHERE token_hash = ?", (self._token_hash(token),)
            )
