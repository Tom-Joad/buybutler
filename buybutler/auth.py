"""Passwords, users and login sessions.

Passwords are hashed with scrypt from the standard library. A session is a
random token in an HttpOnly cookie; the database only keeps its SHA-256, so
a copy of the database can't be used to log in.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import db

log = logging.getLogger("buybutler")

# scrypt cost as OWASP recommends: 128 MiB and about 0.5 s per hash. Python's
# default memory limit (32 MiB) refuses that, so allow 256 MiB. Hashes made
# with weaker parameters (n=2**14 until 2026-12) keep working and are made
# again with these at the next successful login.
_N, _R, _P = 2**17, 8, 1
_MAXMEM = 256 * 1024 * 1024
# One hash at a time, so parallel login attempts can't take 128 MiB each, and
# only four password checks at once (one hashing, three waiting), so a flood
# of logins can't hold every worker thread of the server.
_HASH_LOCK = threading.Lock()
_HASH_SLOTS = threading.BoundedSemaphore(4)
# Whether this thread holds a slot already: one password check keeps its
# slot for all of its hashes, so it can't be refused halfway.
_SLOT_HELD = threading.local()

MIN_PASSWORD_LENGTH = 10
USERNAME_MAX = 64

# The languages of the interface (static/i18n/<code>.json). A user's
# language is one of these, or "" for the browser's own.
LANGUAGES = ("de", "en", "es", "fr", "it", "nl", "pl", "pt", "tr")



@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str
    language: str = ""


class AuthError(ValueError):
    """A user name or password that can't be used."""


class Busy(Exception):
    """Too many passwords waiting to be hashed, or not enough memory for one; try again in a moment."""


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


# A hash at the current cost that matches no password, checked when the user
# name is unknown, so a wrong name takes as long as a wrong password.
_DUMMY_HASH = f"scrypt${_N}${_R}${_P}${_b64(secrets.token_bytes(16))}${_b64(secrets.token_bytes(32))}"


@contextmanager
def _hash_slot() -> Iterator[None]:
    if getattr(_SLOT_HELD, "held", False):
        yield
        return
    if not _HASH_SLOTS.acquire(blocking=False):
        raise Busy
    _SLOT_HELD.held = True
    try:
        yield
    finally:
        _SLOT_HELD.held = False
        _HASH_SLOTS.release()


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
    with _hash_slot(), _HASH_LOCK:
        try:
            return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=dklen)
        except (ValueError, MemoryError) as exc:
            # Out of memory, scrypt raises ValueError: that says nothing
            # about the password, so it must not count as a wrong one.
            log.warning("password_hashing_failed", extra={"error": type(exc).__name__})
            raise Busy from exc


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _N, _R, _P, 32)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        expected, salt_bytes, cost = base64.b64decode(digest), base64.b64decode(salt), (int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False  # not a hash this code wrote
    if scheme != "scrypt" or not expected or cost[0] < 2 or cost[0] & (cost[0] - 1) or min(cost) < 1:
        return False  # scrypt would refuse these with the ValueError it also uses for memory
    return hmac.compare_digest(_scrypt(password, salt_bytes, *cost, len(expected)), expected)


def _weaker(stored: str) -> bool:
    """Whether a hash was made with weaker parameters than the current ones."""
    try:
        _, n, r, p, _, _ = stored.split("$")
        return int(n) < _N or int(r) < _R or int(p) < _P
    except ValueError:
        return False


def check_username(username: str) -> str:
    username = username.strip()
    if not username or len(username) > USERNAME_MAX:
        raise AuthError(f"the user name must have 1 to {USERNAME_MAX} characters")
    if not all(c.isalnum() or c in "._-@" for c in username):
        raise AuthError("the user name may only contain letters, digits and . _ - @")
    return username


def check_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"the password must have at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > 1024:
        raise AuthError("the password is too long")
    return password


def create_user(conn: sqlite3.Connection, username: str, password: str, role: str | None = None,
                password_hash: str | None = None) -> User:
    """Add a user. The very first one becomes admin and gets a list "Home";
    later users start without a list and create or are given their own."""
    username = check_username(username)
    check_password(password)
    if role not in (None, "admin", "member"):
        raise AuthError("the role is admin or member")
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise AuthError("a user with this name exists already")

    stamp = db.now()
    first = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    role = "admin" if first else (role or "member")
    user_id = conn.execute(
        "INSERT INTO users (username, password_hash, role, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (username, password_hash or hash_password(password), role, stamp, stamp),
    ).lastrowid
    if first:
        create_list(conn, user_id, "Home")
    return User(user_id, username, role)


def create_list(conn: sqlite3.Connection, owner_id: int, name: str) -> int:
    stamp = db.now()
    list_id = conn.execute(
        "INSERT INTO lists (name, created_by, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (name, owner_id, stamp, stamp),
    ).lastrowid
    conn.execute(
        "INSERT INTO list_members (list_id, user_id, role, created_at, updated_at) VALUES (?, ?, 'owner', ?, ?)",
        (list_id, owner_id, stamp, stamp),
    )
    return list_id


def new_hash(password: str) -> str:
    check_password(password)
    return hash_password(password)


def set_password(conn: sqlite3.Connection, user_id: int, password: str) -> None:
    store_password(conn, user_id, new_hash(password))


def store_password(conn: sqlite3.Connection, user_id: int, password_hash: str) -> None:
    """Change a password, end every session of that user, also a login that
    waits for its second step, and remove their access keys: a key made with
    the old password must not outlast it."""
    conn.execute(
        "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
        (password_hash, db.now(), user_id),
    )
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM auth_challenges WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM api_tokens WHERE user_id = ?", (user_id,))


def _verify_dummy(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def authenticate(conn: sqlite3.Connection, username: str, password: str, rehash: bool = False) -> User | None:
    """The user, if the password is right. With `rehash` (the login), a hash
    with weaker parameters is stored again with the current ones. Raises
    Busy when too many passwords wait to be hashed: nothing was checked."""
    # The hashes hold one slot together; the database write comes after,
    # so a slot never waits for SQLite's write lock.
    with _hash_slot():
        checked = _check(conn, username, password, rehash)
    if checked is None:
        return None
    row, new_hash = checked
    # Written also when the hash stays: it takes the write lock, so a password
    # change can't slip in before the session or key this password is for, and
    # it finds no row when the password was changed since the check.
    if not conn.execute(
        "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
        (new_hash or row["password_hash"], row["id"], row["password_hash"]),
    ).rowcount:
        return None
    return User(row["id"], row["username"], row["role"], row["language"])


def _check(conn: sqlite3.Connection, username: str, password: str,
           rehash: bool) -> tuple[sqlite3.Row, str | None] | None:
    """The user's row and, for a hash to be made again, the new one; or None
    for a wrong name or password."""
    row = conn.execute(
        "SELECT id, username, role, language, password_hash FROM users WHERE username = ?",
        (username.strip(),),
    ).fetchone()
    if row is None:
        _verify_dummy(password)
        return None
    weaker = _weaker(row["password_hash"])
    if not verify_password(password, row["password_hash"]):
        if weaker:
            # A weaker hash is checked faster: without this, the time of a
            # wrong password would tell such a user's name from an unknown one.
            try:
                _verify_dummy(password)
            except Busy:
                pass  # the password was checked and is wrong: that counts
        return None
    if not (rehash and weaker):
        return row, None
    try:
        return row, hash_password(password)
    except Busy:
        # Not enough memory: the login still counts, the next one tries again.
        log.warning("password_rehash_failed", extra={"user_id": row["id"]})
        return row, None


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def start_session(conn: sqlite3.Connection, user_id: int, days: int) -> str:
    token = secrets.token_urlsafe(32)
    stamp = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?)",
        (_token_hash(token), user_id, _iso(stamp), _iso(stamp), _iso(stamp + timedelta(days=days))),
    )
    # Expired sessions are cleared here rather than by a timer.
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (_iso(stamp),))
    return token


def end_session(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def session_user(conn: sqlite3.Connection, token: str, days: int) -> tuple[User | None, bool]:
    """The user a session token belongs to, and whether the session was just
    extended (the caller then renews the cookie, so both expire together)."""
    row = conn.execute(
        "SELECT u.id, u.username, u.role, u.language, s.last_seen_at, s.expires_at"
        " FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (_token_hash(token),),
    ).fetchone()
    if row is None:
        return None, False
    current = datetime.now(timezone.utc)
    if row["expires_at"] < _iso(current):
        return None, False  # start_session() clears it away
    user = User(row["id"], row["username"], row["role"], row["language"])
    # A sliding expiry, written at most once an hour to keep reads cheap.
    if row["last_seen_at"] < _iso(current - timedelta(hours=1)):
        # On a full disk the session stays valid until its old expiry.
        return user, db.write_aside(
            conn,
            "UPDATE sessions SET last_seen_at = ?, expires_at = ? WHERE token_hash = ?",
            (_iso(current), _iso(current + timedelta(days=days)), _token_hash(token)),
        )
    return user, False


class LoginThrottle:
    """Limits password guesses per account and per client address.

    The account limit is what holds: the client address can be forged
    through X-Forwarded-For, the user name being guessed can't be changed.
    The price is that someone can lock an account for a while by guessing
    wrong on purpose. Every attempt is counted before the password is
    checked, so parallel requests can't all slip under the limit; a
    successful one is taken back. Kept in memory; a restart clears it.
    """

    MAX_KEYS = 10_000

    def __init__(self, per_account: int = 5, per_client: int = 20, window: float = 900.0) -> None:
        self.per_account = per_account
        self.per_client = per_client
        self.window = window
        self._attempts: dict[str, list[float]] = {}
        self._swept = 0.0
        self._lock = threading.Lock()

    def _keys(self, username: str | None, client: str) -> list[tuple[str, int]]:
        # None: the account isn't known yet (a passkey login without a name).
        keys = [("client:" + client, self.per_client)]
        if username is not None:
            keys.insert(0, ("user:" + username.strip().casefold(), self.per_account))
        return keys

    def _recent(self, key: str, moment: float) -> list[float]:
        recent = [t for t in self._attempts.get(key, []) if moment - t < self.window]
        if recent:
            self._attempts[key] = recent
        else:
            self._attempts.pop(key, None)
        return recent

    def _limit(self, key: str) -> int:
        return self.per_account if key.startswith("user:") else self.per_client

    def _sweep(self, moment: float) -> None:
        """Drop keys that were never seen again, so rotating addresses can't
        fill the memory. A key at its limit is a lock and is never dropped
        to make room: filling the table with made-up names must not free a
        locked account (begin() refuses new keys while the table is full)."""
        if moment - self._swept < 60 and len(self._attempts) < self.MAX_KEYS:
            return
        self._swept = moment
        for key in list(self._attempts):
            self._recent(key, moment)
        if len(self._attempts) >= self.MAX_KEYS:
            open_keys = [k for k, v in self._attempts.items() if len(v) < self._limit(k)]
            open_keys.sort(key=lambda k: self._attempts[k][-1])
            for key in open_keys[: max(0, len(self._attempts) - self.MAX_KEYS // 2)]:
                del self._attempts[key]

    def begin(self, username: str | None, client: str) -> tuple[int, float | None]:
        """Count an attempt. Returns (seconds to wait, None) when it is refused,
        or (0, token) when it may go ahead; pass the token to succeeded()."""
        with self._lock:
            moment = time.monotonic()
            self._sweep(moment)
            keys = self._keys(username, client)
            if len(self._attempts) + sum(k not in self._attempts for k, _ in keys) > self.MAX_KEYS:
                # Full of locks: refuse rather than drop one.
                return 60, None
            wait = 0
            for key, limit in keys:
                recent = self._recent(key, moment)
                if len(recent) >= limit:
                    wait = max(wait, max(1, int(self.window - (moment - recent[-limit]))))
            if wait:
                return wait, None
            for key, _ in keys:
                self._attempts.setdefault(key, []).append(moment)
            return 0, moment

    def succeeded(self, username: str | None, client: str, token: float) -> None:
        """Take back the attempt of a correct password."""
        with self._lock:
            for key, _ in self._keys(username, client):
                entries = self._attempts.get(key)
                if entries and token in entries:
                    entries.remove(token)
                    if not entries:
                        del self._attempts[key]
