"""API tests against a temporary database; Open Food Facts is mocked."""

from __future__ import annotations

import json
import sqlite3
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from buybutler import auth, config, db
from buybutler.app import create_app

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
H = {"X-Buybutler": "1"}
PASSWORD = "correct horse battery"

OFF_PRODUCT = {
    "status": 1,
    "product": {
        "product_name": "Natural Yoghurt",
        "product_name_de": "Naturjoghurt",
        "product_name_fr": "Yaourt nature",
        "brands": "Example Dairy, Other",
        "categories": "Dairies, Fermented foods, Yoghurts",
        "quantity": "500 g",
        "image_front_url": "https://images.openfoodfacts.org/images/products/400/front.400.jpg",
    },
}


class FakeOff:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.agents: list[str] = []
        self.down = False
        self.status: int | None = None  # answer every lookup with this status

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        self.agents.append(request.headers.get("user-agent", ""))
        if self.down:
            raise httpx.ConnectError("down")
        if self.status is not None:
            return httpx.Response(self.status)
        if request.url.host == "images.openfoodfacts.org":
            return httpx.Response(200, content=JPEG)
        if "/4000000000001" in request.url.path:
            return httpx.Response(200, json=OFF_PRODUCT)
        if "/4000000000097" in request.url.path:
            return httpx.Response(200, json=[])  # not the answer Open Food Facts gives
        return httpx.Response(404, json={"status": 0})


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("BUYBUTLER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BUYBUTLER_OFF_LANGUAGE", "de")
    return config.load()


@pytest.fixture
def fake_off():
    return FakeOff()


@pytest.fixture
def client(settings, fake_off):
    app = create_app(settings, transport=httpx.MockTransport(fake_off.handler))
    with TestClient(app) as c:
        with db.session(settings.database) as conn:
            auth.create_user(conn, "tj", PASSWORD)
        yield c


@pytest.fixture
def logged_in(client):
    r = client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
    assert r.status_code == 200
    return client


def while_locked(settings, *calls) -> list:
    """Runs every call in its own thread while another connection holds the
    write lock, so each reads before any can write; returns what each
    returned or raised, in order."""
    results: list = [None] * len(calls)

    def run(i: int, call) -> None:
        try:
            results[i] = call()
        except Exception as exc:  # noqa: BLE001  (handed to the test)
            results[i] = exc

    with db.session(settings.database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        threads = [threading.Thread(target=run, args=(i, call)) for i, call in enumerate(calls)]
        for t in threads:
            t.start()
        time.sleep(0.5)  # until every call has read and waits for the lock
    for t in threads:
        t.join(15)
    return results


def other_user_with_list(client, settings, name: str = "other") -> TestClient:
    """A second user, logged in, with a list of their own (sent as header)."""
    with db.session(settings.database) as conn:
        auth.create_user(conn, name, PASSWORD)
    other = TestClient(client.app)
    other.post("/api/session", json={"username": name, "password": PASSWORD}, headers=H)
    own = other.post("/api/lists", json={"name": f"{name}'s list"}, headers=H).json()
    other.headers["X-Buybutler-List"] = str(own["id"])
    return other


def make_product(c, **kw) -> dict:
    body = {"name": "Rye bread"} | kw
    r = c.post("/api/products", json=body, headers=H)
    assert r.status_code == 201, r.text
    return r.json()


def rate(c, product_id: int, **kw) -> dict:
    body = {"buy_again": True} | kw
    r = c.post(f"/api/products/{product_id}/ratings", json=body, headers=H)
    assert r.status_code == 201, r.text
    return r.json()


# ---- login ---------------------------------------------------------------


def test_health_needs_no_login(client):
    assert client.get("/health").json()["status"] == "ok"


def test_api_needs_login(client):
    assert client.get("/api/products").status_code == 401
    assert client.get("/api/session").status_code == 401


def test_login_and_logout(client):
    r = client.post("/api/session", json={"username": "TJ", "password": PASSWORD}, headers=H)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert client.get("/api/session").json() == {"username": "tj", "role": "admin", "currency": "EUR",
                                                  "language": ""}
    assert client.delete("/api/session", headers=H).status_code == 204
    assert client.get("/api/session").status_code == 401


def test_session_token_is_stored_hashed(client, settings):
    client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
    token = client.cookies.get("buybutler_session")
    with db.session(settings.database) as conn:
        stored = [r[0] for r in conn.execute("SELECT token_hash FROM sessions")]
    assert token and token not in stored and len(stored) == 1


def test_wrong_password_and_throttle(client):
    for _ in range(5):
        r = client.post("/api/session", json={"username": "tj", "password": "wrong password"}, headers=H)
        assert r.status_code == 401
    r = client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0


def test_lockout_is_per_account(client, settings):
    with db.session(settings.database) as conn:
        auth.create_user(conn, "sam", PASSWORD)
    for _ in range(4):
        client.post("/api/session", json={"username": "tj", "password": "wrong password"}, headers=H)
    # A correct login with another account must not reset the count for tj.
    other = TestClient(client.app)
    assert other.post("/api/session", json={"username": "sam", "password": PASSWORD}, headers=H).status_code == 200
    client.post("/api/session", json={"username": "tj", "password": "wrong password"}, headers=H)
    r = client.post("/api/session", json={"username": "TJ", "password": PASSWORD}, headers=H)
    assert r.status_code == 429
    # sam is not affected by tj's lockout.
    assert other.post("/api/session", json={"username": "sam", "password": PASSWORD}, headers=H).status_code == 200


def test_password_change_is_throttled(logged_in):
    for _ in range(5):
        r = logged_in.post("/api/session/password", json={"current": "wrong password", "new": "x" * 12}, headers=H)
        assert r.status_code == 400
    r = logged_in.post("/api/session/password", json={"current": PASSWORD, "new": "x" * 12}, headers=H)
    assert r.status_code == 429


def old_hash(monkeypatch, password: str) -> str:
    """A hash with the parameters used until 2026-12 (n=2**14)."""
    with monkeypatch.context() as m:
        m.setattr(auth, "_N", 2**14)
        return auth.hash_password(password)


def stored_hash(settings, value: str | None = None) -> str:
    with db.session(settings.database) as conn:
        if value is not None:
            conn.execute("UPDATE users SET password_hash = ? WHERE username = 'tj'", (value,))
        return conn.execute("SELECT password_hash FROM users WHERE username = 'tj'").fetchone()[0]


def test_old_hash_logs_in_and_is_made_again(client, settings, monkeypatch):
    old = stored_hash(settings, old_hash(monkeypatch, PASSWORD))
    assert old.startswith("scrypt$16384$8$1$")
    assert client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H).status_code == 200
    new = stored_hash(settings)
    assert new.startswith("scrypt$131072$8$1$")
    # The new hash works, and a login with current parameters leaves it alone.
    assert client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H).status_code == 200
    assert stored_hash(settings) == new


def test_old_hash_refuses_a_wrong_password_and_still_locks(client, settings, monkeypatch):
    old = stored_hash(settings, old_hash(monkeypatch, PASSWORD))
    dummy = []
    real_dummy = auth._verify_dummy
    monkeypatch.setattr(auth, "_verify_dummy", lambda password: dummy.append(1) or real_dummy(password))
    for _ in range(5):
        r = client.post("/api/session", json={"username": "tj", "password": "wrong password"}, headers=H)
        assert r.status_code == 401
    # Each wrong password also cost a hash at the current parameters, as for an unknown name.
    assert len(dummy) == 5
    r = client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
    assert r.status_code == 429
    assert stored_hash(settings) == old


class SlotsTaken:
    """Holds every hashing slot, as a flood of parallel logins would."""

    def __enter__(self):
        self.taken = 0
        while auth._HASH_SLOTS.acquire(blocking=False):
            self.taken += 1
        return self

    def __exit__(self, *exc):
        for _ in range(self.taken):
            auth._HASH_SLOTS.release()


def test_busy_hashing_refuses_without_locking_the_account(client):
    with SlotsTaken():
        for _ in range(6):
            r = client.post("/api/session", json={"username": "tj", "password": "wrong password"}, headers=H)
            assert r.status_code == 429 and r.headers["retry-after"] == "1"
    # Nothing was checked, so nothing counts towards the lockout.
    assert client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H).status_code == 200


def test_busy_hashing_in_a_password_check_does_not_count(logged_in):
    with SlotsTaken():
        for _ in range(6):
            r = logged_in.post("/api/session/password", json={"current": PASSWORD, "new": "x" * 12}, headers=H)
            assert r.status_code == 429 and r.headers["retry-after"] == "1"
    r = logged_in.post("/api/session/password", json={"current": PASSWORD, "new": "x" * 12}, headers=H)
    assert r.status_code == 204


class CountingSlots:
    def __init__(self, slots):
        self.slots, self.acquired = slots, 0

    def acquire(self, blocking=True):
        self.acquired += 1
        return self.slots.acquire(blocking=blocking)

    def release(self):
        self.slots.release()


def test_a_password_check_takes_one_slot_for_all_its_hashes(client, settings, monkeypatch):
    # A wrong password against an old hash runs two hashes (its own and the
    # dummy). If the second could be refused as busy, the attempt would be
    # taken back although the password was checked.
    stored_hash(settings, old_hash(monkeypatch, PASSWORD))
    slots = CountingSlots(auth._HASH_SLOTS)
    monkeypatch.setattr(auth, "_HASH_SLOTS", slots)
    assert client.post("/api/session", json={"username": "tj", "password": "wrong password"},
                       headers=H).status_code == 401
    assert slots.acquired == 1


def little_memory(monkeypatch):
    """Enough for a hash with the old parameters, not for a current one."""
    real = auth.hashlib.scrypt

    def scrypt(*args, n, **kwargs):
        if n > 2**14:
            raise ValueError("memory limit exceeded")  # how scrypt reports it
        return real(*args, n=n, **kwargs)

    monkeypatch.setattr(auth.hashlib, "scrypt", scrypt)


def test_out_of_memory_is_no_wrong_password(client, monkeypatch):
    with monkeypatch.context() as m:
        little_memory(m)
        for _ in range(7):
            r = client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
            assert r.status_code == 429 and r.headers["retry-after"] == "1"
    assert client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H).status_code == 200


def test_out_of_memory_for_the_dummy_hash_still_counts(client, settings, monkeypatch):
    # The old hash was checked and didn't match: guessing must hit the lockout.
    stored_hash(settings, old_hash(monkeypatch, PASSWORD))
    little_memory(monkeypatch)
    for _ in range(5):
        r = client.post("/api/session", json={"username": "tj", "password": "wrong password"}, headers=H)
        assert r.status_code == 401
    r = client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 1


def test_login_counts_when_the_rehash_fails(client, settings, monkeypatch):
    old = stored_hash(settings, old_hash(monkeypatch, PASSWORD))

    little_memory(monkeypatch)
    assert client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H).status_code == 200
    assert stored_hash(settings) == old


def test_used_session_renews_the_cookie(logged_in, settings):
    assert "set-cookie" not in logged_in.get("/api/session").headers
    with db.session(settings.database) as conn:
        conn.execute("UPDATE sessions SET last_seen_at = '2000-01-01T00:00:00.000Z'")
    r = logged_in.get("/api/session")
    assert r.status_code == 200
    assert "buybutler_session=" in r.headers["set-cookie"] and "Max-Age=" in r.headers["set-cookie"]


def full_disk(monkeypatch):
    """Every commit that wrote something fails, as on a full disk in WAL mode."""
    commits = []

    class Full(sqlite3.Connection):
        def commit(self):
            if self.in_transaction:
                commits.append(1)
                error = sqlite3.OperationalError("database or disk is full")
                error.sqlite_errorcode = sqlite3.SQLITE_FULL
                raise error

    real = sqlite3.connect
    monkeypatch.setattr(db.sqlite3, "connect", lambda *a, **kw: real(*a, factory=Full, **kw))
    return commits


def test_a_full_disk_logs_nobody_out(logged_in, settings, monkeypatch):
    monkeypatch.setattr(db, "_aside_paused_until", 0.0)
    age_session(settings)
    commits = full_disk(monkeypatch)
    for _ in range(3):
        r = logged_in.get("/api/session")
        assert r.status_code == 200 and "set-cookie" not in r.headers
    assert len(commits) == 1  # not on every request


def test_a_read_only_disk_does_not_lock_the_account(client, settings, monkeypatch):
    client = TestClient(client.app, raise_server_exceptions=False)
    real = db.connect

    def read_only(path):
        conn = real(path)
        conn.execute("PRAGMA query_only = ON")
        return conn

    with monkeypatch.context() as m:
        m.setattr(db, "connect", read_only)
        for _ in range(6):
            assert client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H).status_code == 500
    assert client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H).status_code == 200


def test_a_locked_database_pauses_no_writes(settings, monkeypatch):
    db.migrate(settings.database)
    monkeypatch.setattr(db, "_aside_paused_until", 0.0)
    with db.session(settings.database) as writer, db.session(settings.database) as conn:
        conn.execute("PRAGMA busy_timeout = 10")
        writer.execute("BEGIN IMMEDIATE")
        assert not db.write_aside(conn, "DELETE FROM sessions WHERE token_hash = ?", ("x",))
        writer.rollback()
        assert db.write_aside(conn, "DELETE FROM sessions WHERE token_hash = ?", ("x",))


def test_a_password_change_ends_a_login_under_way(client, settings, monkeypatch):
    real = auth._check

    def change_after_the_check(conn, *args):
        checked = real(conn, *args)
        monkeypatch.setattr(auth, "_check", real)
        with db.session(settings.database) as other:
            auth.set_password(other, checked[0]["id"], "another password")
        return checked

    monkeypatch.setattr(auth, "_check", change_after_the_check)
    r = client.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
    assert r.status_code == 401
    with db.session(settings.database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_unknown_user_is_like_wrong_password(client):
    r = client.post("/api/session", json={"username": "nobody", "password": PASSWORD}, headers=H)
    assert r.status_code == 401
    assert r.json()["detail"] == "wrong user name or password"


def test_changes_need_the_csrf_header(logged_in):
    assert logged_in.post("/api/products", json={"name": "x"}).status_code == 403
    assert logged_in.post("/api/session", json={"username": "tj", "password": PASSWORD}).status_code == 403


def test_change_password_keeps_this_session_only(logged_in, settings):
    other = TestClient(logged_in.app)
    other.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
    assert other.get("/api/session").status_code == 200
    r = logged_in.post(
        "/api/session/password", json={"current": PASSWORD, "new": "another long password"}, headers=H
    )
    assert r.status_code == 204
    assert logged_in.get("/api/session").status_code == 200
    assert other.get("/api/session").status_code == 401


def test_language_is_kept_per_user(logged_in, settings):
    r = logged_in.put("/api/account/language", json={"language": "tr"}, headers=H)
    assert r.status_code == 200 and r.json()["language"] == "tr"
    # Another device of the same user gets it with the login.
    other = TestClient(logged_in.app)
    assert other.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H).json()["language"] == "tr"
    assert other.get("/api/session").json()["language"] == "tr"
    # Other users keep their own.
    second = other_user_with_list(logged_in, settings)
    assert second.get("/api/session").json()["language"] == ""
    # Back to the browser's language.
    assert logged_in.put("/api/account/language", json={"language": ""}, headers=H).json()["language"] == ""
    with db.session(settings.database) as conn:
        row = conn.execute("SELECT language, created_at, updated_at FROM users WHERE username = 'tj'").fetchone()
    assert row["language"] == "" and row["updated_at"] > row["created_at"]


def test_language_must_be_one_of_the_interface(logged_in):
    for bad in ("xx", "deu", "DE", None):
        assert logged_in.put("/api/account/language", json={"language": bad}, headers=H).status_code == 422
    assert logged_in.put("/api/account/language", json={"language": "de"}).status_code == 403
    assert TestClient(logged_in.app).put("/api/account/language", json={"language": "de"}, headers=H).status_code == 401


def test_security_headers(client):
    r = client.get("/")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


# ---- products and ratings --------------------------------------------------


def test_every_row_has_time_stamps(logged_in):
    p = make_product(logged_in)
    r = rate(logged_in, p["id"], stars=4, reason="Good crust", store="Bakery")
    for row in (p, r):
        assert row["created_at"].endswith("Z") and row["updated_at"].endswith("Z")
    assert len(r["rated_on"]) == 10


def test_rating_holds_verdict_and_stars(logged_in):
    p = make_product(logged_in)
    r = rate(logged_in, p["id"], buy_again=False, stars=2, reason="Too sweet")
    assert r["buy_again"] is False and r["stars"] == 2 and r["user"] == "tj"
    bad = logged_in.post(f"/api/products/{p['id']}/ratings", json={"buy_again": True, "stars": 6}, headers=H)
    assert bad.status_code == 422


def test_newest_rating_counts_and_history_stays(logged_in):
    p = make_product(logged_in)
    rate(logged_in, p["id"], buy_again=True, stars=5, rated_on="2026-01-10")
    rate(logged_in, p["id"], buy_again=False, stars=1, reason="Recipe changed", rated_on="2026-09-01")
    # Entered later, but for an earlier day: doesn't replace the verdict.
    rate(logged_in, p["id"], buy_again=True, stars=4, rated_on="2026-05-01")
    detail = logged_in.get(f"/api/products/{p['id']}").json()
    assert detail["rating"]["buy_again"] is False
    assert detail["rating"]["reason"] == "Recipe changed"
    assert detail["rating_count"] == 3
    assert [r["rated_on"] for r in detail["ratings"]] == ["2026-09-01", "2026-05-01", "2026-01-10"]


def test_lists_and_filters(logged_in):
    a = make_product(logged_in, name="Oat milk", category="Drinks")
    b = make_product(logged_in, name="Gouda", category="Cheese")
    make_product(logged_in, name="Unrated thing")
    rate(logged_in, a["id"], buy_again=True, store="Market A", stars=5)
    rate(logged_in, b["id"], buy_again=False, store="Market B", reason="Rubbery", stars=1)

    def names(**params):
        r = logged_in.get("/api/products", params=params)
        assert r.status_code == 200
        return sorted(p["name"] for p in r.json()["products"])

    assert names(verdict="buy") == ["Oat milk"]
    assert names(verdict="skip") == ["Gouda"]
    assert names(verdict="unrated") == ["Unrated thing"]
    assert names(q="rubber") == ["Gouda"]
    assert names(q="%") == []
    assert names(store="market a") == ["Oat milk"]
    assert names(category="cheese") == ["Gouda"]
    stars = logged_in.get("/api/products", params={"sort": "stars"}).json()["products"]
    assert [p["name"] for p in stars] == ["Oat milk", "Gouda", "Unrated thing"]
    facets = logged_in.get("/api/facets").json()
    assert facets == {"stores": ["Market A", "Market B"], "categories": ["Cheese", "Drinks"]}


def test_edit_rating_sets_updated_at(logged_in):
    p = make_product(logged_in)
    r = rate(logged_in, p["id"], stars=3)
    u = logged_in.patch(f"/api/ratings/{r['id']}", json={"reason": "Fixed typo", "clear_stars": True}, headers=H)
    assert u.status_code == 200
    body = u.json()
    assert body["reason"] == "Fixed typo" and body["stars"] is None
    assert body["created_at"] == r["created_at"] and body["updated_at"] >= r["updated_at"]


def test_barcode_unique_and_valid(logged_in):
    make_product(logged_in, barcode="4000000000002")
    r = logged_in.post("/api/products", json={"name": "x", "barcode": "4000000000002"}, headers=H)
    assert r.status_code == 409
    r = logged_in.post("/api/products", json={"name": "x", "barcode": "12ab"}, headers=H)
    assert r.status_code == 422
    # Products without a barcode don't collide.
    make_product(logged_in, name="Bakery roll")
    make_product(logged_in, name="Bakery bun")


def test_patch_product(logged_in):
    p = make_product(logged_in, barcode="4000000000002")
    r = logged_in.patch(f"/api/products/{p['id']}", json={"name": "Dark rye", "barcode": ""}, headers=H)
    assert r.status_code == 200
    assert r.json()["name"] == "Dark rye" and r.json()["barcode"] is None
    assert logged_in.patch(f"/api/products/{p['id']}", json={"name": " "}, headers=H).status_code == 422


def test_delete_product_removes_ratings_and_pictures(logged_in, settings):
    p = make_product(logged_in)
    r = rate(logged_in, p["id"])
    logged_in.put(f"/api/ratings/{r['id']}/photo", content=JPEG, headers=H)
    logged_in.put(f"/api/products/{p['id']}/image", content=PNG, headers=H)
    assert len(list((settings.images).rglob("*.*"))) == 2
    assert logged_in.delete(f"/api/products/{p['id']}", headers=H).status_code == 204
    assert logged_in.get(f"/api/products/{p['id']}").status_code == 404
    assert list(settings.images.rglob("*.*")) == []


# ---- pictures --------------------------------------------------------------


def test_photo_upload_and_download(logged_in):
    p = make_product(logged_in)
    r = rate(logged_in, p["id"])
    up = logged_in.put(f"/api/ratings/{r['id']}/photo", content=JPEG, headers=H | {"Content-Type": "image/jpeg"})
    assert up.status_code == 200
    url = up.json()["photo"]
    got = logged_in.get(url)
    assert got.status_code == 200 and got.content == JPEG
    assert got.headers["content-type"] == "image/jpeg"


def test_a_picture_gone_before_the_request_is_not_found(logged_in, settings):
    p = make_product(logged_in)
    url = logged_in.put(f"/api/products/{p['id']}/image", content=JPEG, headers=H).json()["image"]
    (settings.images / "products" / url.rsplit("/", 1)[1]).unlink()
    assert logged_in.get(url).status_code == 404


def test_a_picture_deleted_while_answering_is_no_server_error(logged_in, settings, monkeypatch):
    from buybutler import images

    p = make_product(logged_in)
    url = logged_in.put(f"/api/products/{p['id']}/image", content=JPEG, headers=H).json()["image"]
    target = settings.images / "products" / url.rsplit("/", 1)[1]

    class DeletingTypes(dict):
        """Deletes the picture once the route has checked it, before the answer goes out."""

        def __getitem__(self, key):
            target.unlink(missing_ok=True)
            return super().__getitem__(key)

    monkeypatch.setattr(images, "MEDIA_TYPES", DeletingTypes(images.MEDIA_TYPES))
    no_raise = TestClient(logged_in.app, raise_server_exceptions=False, cookies=logged_in.cookies)
    got = no_raise.get(url)
    assert got.status_code == 200 and got.content == JPEG
    assert got.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert not target.exists()
    assert no_raise.get(url).status_code == 404


def age_session(settings) -> None:
    """Make the next request extend the session."""
    with db.session(settings.database) as conn:
        conn.execute("UPDATE sessions SET last_seen_at = '2000-01-01T00:00:00.000Z'")


def assert_renewed(r) -> None:
    assert r.status_code == 200, r.text
    cookie = r.headers["set-cookie"]
    assert "buybutler_session=" in cookie and "Max-Age=" in cookie


def test_a_picture_request_renews_the_cookie(logged_in, settings):
    p = make_product(logged_in)
    url = logged_in.put(f"/api/products/{p['id']}/image", content=PNG, headers=H).json()["image"]
    age_session(settings)
    assert_renewed(logged_in.get(url))
    assert "set-cookie" not in logged_in.get(url).headers


def test_a_product_picture_upload_renews_the_cookie(logged_in, settings):
    p = make_product(logged_in)
    age_session(settings)
    assert_renewed(logged_in.put(f"/api/products/{p['id']}/image", content=PNG, headers=H))


def test_a_rating_photo_upload_renews_the_cookie(logged_in, settings):
    r = rate(logged_in, make_product(logged_in)["id"])
    age_session(settings)
    assert_renewed(logged_in.put(f"/api/ratings/{r['id']}/photo", content=JPEG, headers=H))


def test_photo_rejects_other_files(logged_in):
    p = make_product(logged_in)
    r = logged_in.put(f"/api/products/{p['id']}/image", content=b"<svg></svg>", headers=H)
    assert r.status_code == 415


def test_photo_size_limit(logged_in, settings):
    p = make_product(logged_in)
    big = JPEG + b"\x00" * (settings.max_upload_mb * 1024 * 1024)
    assert logged_in.put(f"/api/products/{p['id']}/image", content=big, headers=H).status_code == 413


def test_large_bodies_are_refused_before_the_login(client):
    big = b'{"username": "tj", "password": "' + b"x" * (1024 * 1024) + b'"}'
    r = client.post("/api/session", content=big, headers={**H, "Content-Type": "application/json"})
    assert r.status_code == 413
    assert r.json() == {"detail": "the request is too large"}
    assert r.headers["x-content-type-options"] == "nosniff"


def test_large_bodies_without_a_length_are_refused(client):
    def chunks():
        for _ in range(20):
            yield b"x" * 100_000

    r = client.post("/api/session", content=chunks(), headers={**H, "Content-Type": "application/json"})
    assert r.status_code == 413


def test_bodies_below_the_limit_still_arrive(logged_in):
    # A store's order of 2000 long keys, the largest body the interface sends.
    keys = ["t:" + "ü" * 100] * 2000
    r = logged_in.put("/api/shopping/order", json={"store": "", "keys": keys}, headers=H)
    assert r.status_code == 204


def test_pictures_keep_their_own_limit(logged_in):
    p = make_product(logged_in)
    r = rate(logged_in, p["id"])
    big = JPEG + b"\x00" * (2 * 1024 * 1024)
    assert logged_in.put(f"/api/products/{p['id']}/image", content=big, headers=H).status_code == 200
    assert logged_in.put(f"/api/ratings/{r['id']}/photo", content=big, headers=H).status_code == 200


def test_upload_needs_login(client):
    assert client.put("/api/products/1/image", content=JPEG, headers=H).status_code == 401


def test_picture_names_are_checked(logged_in):
    assert logged_in.get("/images/products/..%2Fbuybutler.sqlite3").status_code == 404
    assert logged_in.get("/images/other/abc.jpg").status_code == 404


# ---- households ------------------------------------------------------------


def test_households_are_separate(logged_in, settings):
    p = make_product(logged_in, barcode="4000000000002")
    r = rate(logged_in, p["id"])
    up = logged_in.put(f"/api/ratings/{r['id']}/photo", content=JPEG, headers=H).json()
    # A second household as the user management will create it.
    other = other_user_with_list(logged_in, settings)
    assert other.get("/api/products").json()["products"] == []
    assert other.get(f"/api/products/{p['id']}").status_code == 404
    assert other.patch(f"/api/ratings/{r['id']}", json={"reason": "x"}, headers=H).status_code == 404
    assert other.get(up["photo"]).status_code == 404
    # The same barcode can exist once per household.
    assert other.post("/api/products", json={"name": "x", "barcode": "4000000000002"}, headers=H).status_code == 201
    assert other.get("/api/lookup", params={"barcode": "4000000000002"}).json()["product"]["name"] == "x"


# ---- Open Food Facts -------------------------------------------------------


def test_lookup_known_product_skips_open_food_facts(logged_in, fake_off):
    make_product(logged_in, barcode="4000000000002", name="Mine")
    r = logged_in.get("/api/lookup", params={"barcode": "4000000000002"}).json()
    assert r["lookup"] == "known" and r["product"]["name"] == "Mine"
    assert fake_off.calls == []


def test_lookup_suggestion_is_cached(logged_in, fake_off):
    r = logged_in.get("/api/lookup", params={"barcode": "4000000000001"}).json()
    assert r["lookup"] == "found"
    s = r["suggestion"]
    assert s["name"] == "Naturjoghurt" and s["brand"] == "Example Dairy"
    assert s["category"] == "Yoghurts" and s["quantity"] == "500 g" and s["has_image"] is True
    assert "image_url" not in s
    logged_in.get("/api/lookup", params={"barcode": "4000000000001"})
    assert len(fake_off.calls) == 1
    assert fake_off.agents[0].startswith("Buybutler/")


def test_lookup_names_follow_the_users_language(logged_in, fake_off):
    # The setting's language (de) without a language of the user's own.
    logged_in.put("/api/account/language", json={"language": "fr"}, headers=H)
    assert logged_in.get("/api/lookup", params={"barcode": "4000000000001"}).json()["suggestion"]["name"] == "Yaourt nature"
    # No French name on Open Food Facts: the setting's language, then the main name.
    logged_in.put("/api/account/language", json={"language": "it"}, headers=H)
    s = logged_in.get("/api/lookup", params={"barcode": "4000000000001"}).json()["suggestion"]
    assert s["name"] == "Naturjoghurt" and "names" not in s
    assert len(fake_off.calls) == 1
    assert "product_name_tr" in fake_off.calls[0]
    logged_in.put("/api/account/language", json={"language": "fr"}, headers=H)
    assert scan(logged_in, "4000000000001").json()["name"] == "Yaourt nature"


def test_suggestions_cached_before_names_still_work(logged_in, settings, fake_off):
    with db.session(settings.database) as conn:
        conn.execute(
            "INSERT INTO off_cache (barcode, found, data, fetched_at) VALUES (?, 1, ?, ?)",
            ("4000000000005", json.dumps({"barcode": "4000000000005", "name": "Old", "brand": "", "category": "",
                                          "quantity": "", "image_url": ""}), db.now()),
        )
    logged_in.put("/api/account/language", json={"language": "fr"}, headers=H)
    assert logged_in.get("/api/lookup", params={"barcode": "4000000000005"}).json()["suggestion"]["name"] == "Old"
    assert fake_off.calls == []


def test_lookup_not_found_and_failure(logged_in, fake_off):
    assert logged_in.get("/api/lookup", params={"barcode": "4000000000099"}).json()["lookup"] == "not_found"
    assert logged_in.get("/api/lookup", params={"barcode": "4000000000097"}).json()["lookup"] == "failed"
    fake_off.down = True
    assert logged_in.get("/api/lookup", params={"barcode": "4000000000098"}).json()["lookup"] == "failed"
    assert logged_in.get("/api/lookup", params={"barcode": "abc"}).status_code == 422


@pytest.mark.parametrize("call", ["lookup", "scan"])
def test_a_slow_lookup_does_not_block_other_writes(logged_in, settings, fake_off, call):
    # Last seen more than an hour ago: this request extends the session.
    with db.session(settings.database) as conn:
        conn.execute("UPDATE sessions SET last_seen_at = '2020-01-01T00:00:00.000Z'")
    written: list[bool] = []

    def meanwhile(request):
        conn = sqlite3.connect(settings.database, timeout=0)
        try:
            with conn:
                conn.execute("UPDATE users SET language = 'de'")
            written.append(True)
        except sqlite3.OperationalError:
            written.append(False)
        finally:
            conn.close()
        return fake_off.handler(request)

    client = TestClient(create_app(settings, transport=httpx.MockTransport(meanwhile)), cookies=logged_in.cookies)
    if call == "lookup":
        r = client.get("/api/lookup?barcode=4000000000001")
    else:
        r = client.post("/api/products/scan", json={"barcode": "4000000000001"}, headers=H)
    assert r.json()["lookup"] == "found"
    assert written[0]


def test_failed_lookups_log_no_barcode(logged_in, fake_off, caplog):
    caplog.set_level("WARNING", logger="buybutler")
    fake_off.status = 503
    assert logged_in.get("/api/lookup", params={"barcode": "4000000000098"}).json()["lookup"] == "failed"
    fake_off.status = None
    fake_off.down = True
    assert scan(logged_in, "4000000000081").json()["lookup"] == "failed"
    failed = [r for r in caplog.records if r.getMessage() == "lookup_failed"]
    assert [(r.error, getattr(r, "status_code", None)) for r in failed] == [
        ("HTTPStatusError", 503), ("ConnectError", None)]
    text = " ".join(str(r.__dict__) for r in caplog.records)
    assert "4000000000098" not in text and "4000000000081" not in text


def test_lookup_disabled(settings, monkeypatch, fake_off):
    monkeypatch.setenv("BUYBUTLER_OFF_LOOKUP", "false")
    app = create_app(config.load(), transport=httpx.MockTransport(fake_off.handler))
    with TestClient(app) as c:
        with db.session(settings.database) as conn:
            auth.create_user(conn, "tj", PASSWORD)
        c.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
        assert c.get("/api/lookup", params={"barcode": "4000000000001"}).json()["lookup"] == "disabled"
    assert fake_off.calls == []


def test_lookup_switch_also_covers_cached_pictures(settings, monkeypatch, fake_off):
    app = create_app(settings, transport=httpx.MockTransport(fake_off.handler))
    with TestClient(app) as c:
        with db.session(settings.database) as conn:
            auth.create_user(conn, "tj", PASSWORD)
        c.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
        c.get("/api/lookup", params={"barcode": "4000000000001"})
    calls = len(fake_off.calls)
    monkeypatch.setenv("BUYBUTLER_OFF_LOOKUP", "false")
    app = create_app(config.load(), transport=httpx.MockTransport(fake_off.handler))
    with TestClient(app) as c:
        c.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
        p = make_product(c, barcode="4000000000001", name="x", use_suggested_image=True)
    assert p["image"] is None and p["source"] == "manual"
    assert len(fake_off.calls) == calls


def test_create_from_suggestion_downloads_image(logged_in, fake_off):
    logged_in.get("/api/lookup", params={"barcode": "4000000000001"})
    p = make_product(logged_in, barcode="4000000000001", name="Naturjoghurt", use_suggested_image=True)
    # Downloaded in the background after the response.
    p = logged_in.get(f"/api/products/{p['id']}").json()
    assert p["source"] == "openfoodfacts" and p["image"].startswith("/images/products/")
    assert fake_off.calls[-1].startswith("https://images.openfoodfacts.org/")
    assert logged_in.get(p["image"]).content == JPEG


def test_suggested_image_only_from_open_food_facts(settings, fake_off):
    with db.session(settings.database) as conn:
        db.migrate(settings.database)
        conn.execute(
            "INSERT INTO off_cache (barcode, found, data, fetched_at) VALUES (?, 1, ?, ?)",
            (
                "4000000000003",
                json.dumps({"barcode": "4000000000003", "name": "x", "brand": "", "category": "",
                            "quantity": "", "image_url": "https://example.org/evil.jpg"}),
                db.now(),
            ),
        )
    app = create_app(settings, transport=httpx.MockTransport(fake_off.handler))
    with TestClient(app) as c:
        with db.session(settings.database) as conn:
            auth.create_user(conn, "tj", PASSWORD)
        c.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
        p = make_product(c, barcode="4000000000003", name="x", use_suggested_image=True)
    assert p["image"] is None
    assert fake_off.calls == []


def scan(c, barcode: str, client_id: str | None = None):
    body = {"barcode": barcode} | ({"client_id": client_id} if client_id else {})
    return c.post("/api/products/scan", json=body, headers=H)


def test_scan_adds_from_open_food_facts(logged_in, fake_off):
    r = scan(logged_in, "4000000000001", "scan-0000000000000001")
    assert r.status_code == 201
    p = r.json()
    assert (p["scan"], p["lookup"]) == ("added", "found")
    assert (p["name"], p["brand"], p["category"], p["quantity"]) == ("Naturjoghurt", "Example Dairy", "Yoghurts", "500 g")
    assert p["barcode"] == "4000000000001" and p["rating"] is None and p["source"] == "openfoodfacts"
    # The picture follows in the background.
    assert logged_in.get(f"/api/products/{p['id']}").json()["image"].startswith("/images/products/")


def test_scan_unknown_barcode_is_named_after_it(logged_in, fake_off):
    p = scan(logged_in, "4000000000099").json()
    assert (p["scan"], p["lookup"], p["name"], p["source"]) == ("added", "not_found", "4000000000099", "manual")
    fake_off.down = True
    p = scan(logged_in, "4000000000098").json()
    assert (p["scan"], p["lookup"], p["name"]) == ("added", "failed", "4000000000098")


def test_scan_known_barcode_returns_the_product(logged_in, fake_off):
    mine = make_product(logged_in, barcode="4000000000002", name="Mine")
    r = scan(logged_in, "4000000000002")
    assert r.status_code == 200
    assert (r.json()["id"], r.json()["scan"]) == (mine["id"], "known")
    assert fake_off.calls == []
    assert len(logged_in.get("/api/products").json()["products"]) == 1


def test_scan_repeated_request_returns_the_first(logged_in, fake_off):
    first = scan(logged_in, "4000000000001", "scan-0000000000000002").json()
    again = scan(logged_in, "4000000000001", "scan-0000000000000002")
    assert again.status_code == 200
    assert (again.json()["id"], again.json()["scan"]) == (first["id"], "added")
    assert len(logged_in.get("/api/products").json()["products"]) == 1


def test_scan_checks_the_barcode(logged_in):
    assert scan(logged_in, "12ab").status_code == 422
    assert scan(logged_in, "123").status_code == 422


def test_scan_without_lookup(settings, monkeypatch, fake_off):
    monkeypatch.setenv("BUYBUTLER_OFF_LOOKUP", "false")
    app = create_app(config.load(), transport=httpx.MockTransport(fake_off.handler))
    with TestClient(app) as c:
        with db.session(settings.database) as conn:
            auth.create_user(conn, "tj", PASSWORD)
        c.post("/api/session", json={"username": "tj", "password": PASSWORD}, headers=H)
        p = scan(c, "4000000000001").json()
    assert (p["lookup"], p["name"]) == ("disabled", "4000000000001")
    assert fake_off.calls == []


# ---- database --------------------------------------------------------------


def test_migrate_is_idempotent(settings):
    assert db.migrate(settings.database) == (0, len(db.MIGRATIONS))
    assert db.migrate(settings.database) == (len(db.MIGRATIONS), len(db.MIGRATIONS))


def test_refuses_newer_schema(settings):
    db.migrate(settings.database)
    conn = sqlite3.connect(settings.database)
    conn.execute(f"PRAGMA user_version = {len(db.MIGRATIONS) + 1}")
    conn.close()
    with pytest.raises(RuntimeError):
        db.migrate(settings.database)


# ---- prices ----------------------------------------------------------------


def add_price(c, product_id: int, **kw) -> dict:
    body = {"amount_cents": 249} | kw
    r = c.post(f"/api/products/{product_id}/prices", json=body, headers=H)
    assert r.status_code == 201, r.text
    return r.json()


def test_price_is_optional_and_has_time_stamps(logged_in):
    p = make_product(logged_in)
    assert p["price"] is None
    pr = add_price(logged_in, p["id"], quantity=500, unit="g", store="Market A", bought_on="2026-10-01")
    assert pr["amount_cents"] == 249 and pr["unit_price"] == {"amount_cents": 498, "per": "kg"}
    assert pr["created_at"].endswith("Z") and pr["user"] == "tj" and pr["on_offer"] is False


def test_rating_can_carry_a_price(logged_in):
    p = make_product(logged_in)
    r = rate(logged_in, p["id"], store="Market B", rated_on="2026-10-02",
             price={"amount_cents": 199, "quantity": 1.5, "unit": "l"})
    detail = logged_in.get(f"/api/products/{p['id']}").json()
    assert len(detail["prices"]) == 1
    pr = detail["prices"][0]
    assert pr["rating_id"] == r["id"] and pr["store"] == "Market B" and pr["bought_on"] == "2026-10-02"
    assert pr["unit_price"] == {"amount_cents": 133, "per": "l"}
    # Without a price nothing is stored.
    rate(logged_in, p["id"])
    assert len(logged_in.get(f"/api/products/{p['id']}").json()["prices"]) == 1


def test_nested_price_with_a_used_client_id_is_a_conflict_not_an_error(logged_in):
    p = make_product(logged_in)
    first = logged_in.post(f"/api/products/{p['id']}/prices", json={"amount_cents": 100, "client_id": "price-00000000001"},
                           headers=H)
    assert first.status_code == 201
    body = {"buy_again": True, "client_id": "rating-00000000001", "price": {"amount_cents": 150, "client_id": "price-00000000001"}}
    r = logged_in.post(f"/api/products/{p['id']}/ratings", json=body, headers=H)
    assert r.status_code == 409
    # Nothing of the request stayed: no rating, and the first price is untouched.
    detail = logged_in.get(f"/api/products/{p['id']}").json()
    assert detail["ratings"] == [] and [x["amount_cents"] for x in detail["prices"]] == [100]


def test_price_summary_skips_offers_and_converts_units(logged_in):
    p = make_product(logged_in)
    add_price(logged_in, p["id"], amount_cents=450, quantity=1, unit="kg", bought_on="2026-01-01")
    add_price(logged_in, p["id"], amount_cents=249, quantity=500, unit="g", bought_on="2026-05-01")
    add_price(logged_in, p["id"], amount_cents=99, quantity=500, unit="g", on_offer=True, bought_on="2026-06-01")
    add_price(logged_in, p["id"], amount_cents=279, quantity=500, unit="G", bought_on="2026-09-01")
    # Another unit basis doesn't count against per-kg prices.
    add_price(logged_in, p["id"], amount_cents=10, quantity=1, unit="piece", bought_on="2026-02-01")
    summary = logged_in.get(f"/api/products/{p['id']}").json()["price"]
    assert summary["last"]["amount_cents"] == 279
    assert summary["basis"] == "kg"
    assert summary["lowest"]["amount_cents"] == 450  # 4.50 per kg
    assert summary["highest"]["amount_cents"] == 279  # 5.58 per kg
    assert summary["count"] == 5


def test_unit_price_rounds_half_up(logged_in):
    p = make_product(logged_in)
    pr = add_price(logged_in, p["id"], amount_cents=349, quantity=400, unit="g")
    assert pr["unit_price"] == {"amount_cents": 873, "per": "kg"}


def test_unit_price_of_half_a_cent_is_exact():
    from buybutler import prices
    rows = [(cents, grams) for grams in range(1, 1001) for cents in (1, 9, 63, 65, 249)
            if (cents * 2000) % grams == 0 and (cents * 2000 // grams) % 2]
    assert rows
    for cents, grams in rows:
        row = {"amount_cents": cents, "quantity": float(grams), "unit": "g"}
        assert prices.unit_price(row)["amount_cents"] == (cents * 2000 // grams + 1) // 2, (cents, grams)


def test_piece_in_the_interface_languages():
    from buybutler import prices
    for unit in ("piece", "Stück", "pièce", "pieza", "pezzo", "stuk", "szt", "unidade", "adet"):
        assert prices.base_unit(6, unit) == (6, "piece"), unit


def test_price_summary_without_quantities(logged_in):
    p = make_product(logged_in)
    add_price(logged_in, p["id"], amount_cents=300, bought_on="2026-01-01")
    add_price(logged_in, p["id"], amount_cents=200, bought_on="2026-02-01")
    add_price(logged_in, p["id"], amount_cents=500, quantity=1, unit="kg", bought_on="2025-01-01")
    s = logged_in.get(f"/api/products/{p['id']}").json()["price"]
    assert s["basis"] is None and s["lowest"]["amount_cents"] == 200 and s["highest"]["amount_cents"] == 300


def test_price_validation(logged_in):
    p = make_product(logged_in)
    for body in ({"amount_cents": -1}, {"amount_cents": 100, "quantity": 0, "unit": "g"},
                 {"amount_cents": 100, "quantity": 5}, {"amount_cents": 10_000_001},
                 {"amount_cents": 100, "unit": "x" * 21}):
        r = logged_in.post(f"/api/products/{p['id']}/prices", json=body, headers=H)
        assert r.status_code == 422, body


def test_edit_and_delete_price(logged_in):
    p = make_product(logged_in)
    pr = add_price(logged_in, p["id"], quantity=500, unit="g")
    u = logged_in.patch(f"/api/prices/{pr['id']}", json={"amount_cents": 199, "on_offer": True}, headers=H).json()
    assert u["amount_cents"] == 199 and u["on_offer"] is True and u["created_at"] == pr["created_at"]
    u = logged_in.patch(f"/api/prices/{pr['id']}", json={"clear_quantity": True}, headers=H).json()
    assert u["quantity"] is None and u["unit"] == "" and u["unit_price"] is None
    bad = logged_in.patch(f"/api/prices/{pr['id']}", json={"quantity": 2}, headers=H)
    assert bad.status_code == 422
    assert logged_in.delete(f"/api/prices/{pr['id']}", headers=H).status_code == 204
    assert logged_in.get(f"/api/products/{p['id']}").json()["price"] is None


def test_list_shows_and_sorts_by_last_price(logged_in):
    a = make_product(logged_in, name="Dear")
    b = make_product(logged_in, name="Cheap")
    make_product(logged_in, name="No price")
    add_price(logged_in, a["id"], amount_cents=500)
    add_price(logged_in, b["id"], amount_cents=900, bought_on="2026-01-01")
    add_price(logged_in, b["id"], amount_cents=100, bought_on="2026-02-01")
    products = logged_in.get("/api/products", params={"sort": "price"}).json()["products"]
    assert [x["name"] for x in products] == ["Cheap", "Dear", "No price"]
    assert products[0]["price"]["last"]["amount_cents"] == 100 and products[2]["price"] is None


def test_prices_stay_in_their_household(logged_in, settings):
    p = make_product(logged_in)
    pr = add_price(logged_in, p["id"])
    other = other_user_with_list(logged_in, settings)
    assert other.patch(f"/api/prices/{pr['id']}", json={"amount_cents": 1}, headers=H).status_code == 404
    assert other.delete(f"/api/prices/{pr['id']}", headers=H).status_code == 404
    assert other.post(f"/api/products/{p['id']}/prices", json={"amount_cents": 1}, headers=H).status_code == 404


def test_migration_from_the_first_schema(settings):
    conn = sqlite3.connect(settings.database)
    conn.executescript(db.MIGRATIONS[0] + "PRAGMA user_version = 1;")
    conn.close()
    assert db.migrate(settings.database) == (1, len(db.MIGRATIONS))
    conn = sqlite3.connect(settings.database)
    assert conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0] == 0
    conn.close()


def test_users_from_before_languages_follow_the_browser(settings):
    # A 1.0 database (schema 6) with a user; migration 7 adds the language.
    conn = sqlite3.connect(settings.database)
    conn.executescript("".join(db.MIGRATIONS[:6]) + "PRAGMA user_version = 6;")
    conn.close()
    conn = sqlite3.connect(settings.database)
    conn.execute(
        "INSERT INTO users (username, password_hash, role, created_at, updated_at) VALUES (?, ?, 'admin', ?, ?)",
        ("old", auth.hash_password(PASSWORD), "2026-10-01T00:00:00.000Z", "2026-10-01T00:00:00.000Z"),
    )
    conn.commit()
    conn.close()
    assert db.migrate(settings.database) == (6, len(db.MIGRATIONS))
    with db.session(settings.database) as conn:
        row = conn.execute("SELECT language, updated_at FROM users WHERE username = 'old'").fetchone()
        assert auth.authenticate(conn, "old", PASSWORD).language == ""
    assert row["language"] == "" and row["updated_at"] == "2026-10-01T00:00:00.000Z"


# ---- repeated requests (client_id) -----------------------------------------

CID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def test_repeated_product_create_returns_the_first(logged_in):
    body = {"name": "Oat milk", "barcode": "4000000000002", "client_id": CID}
    first = logged_in.post("/api/products", json=body, headers=H)
    again = logged_in.post("/api/products", json=body, headers=H)
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["id"] == again.json()["id"]
    assert len(logged_in.get("/api/products").json()["products"]) == 1


def test_repeated_rating_with_price_is_stored_once(logged_in):
    p = make_product(logged_in)
    body = {"buy_again": False, "stars": 1, "client_id": CID, "price": {"amount_cents": 199}}
    first = logged_in.post(f"/api/products/{p['id']}/ratings", json=body, headers=H)
    again = logged_in.post(f"/api/products/{p['id']}/ratings", json=body, headers=H)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    detail = logged_in.get(f"/api/products/{p['id']}").json()
    assert detail["rating_count"] == 1 and len(detail["prices"]) == 1


def test_repeated_price_is_stored_once(logged_in):
    p = make_product(logged_in)
    body = {"amount_cents": 249, "client_id": CID}
    a = logged_in.post(f"/api/products/{p['id']}/prices", json=body, headers=H)
    b = logged_in.post(f"/api/products/{p['id']}/prices", json=body, headers=H)
    assert (a.status_code, b.status_code) == (201, 200) and a.json()["id"] == b.json()["id"]


def test_client_id_for_another_product_is_refused(logged_in):
    p = make_product(logged_in, name="A")
    q = make_product(logged_in, name="B")
    logged_in.post(f"/api/products/{p['id']}/ratings", json={"buy_again": True, "client_id": CID}, headers=H)
    r = logged_in.post(f"/api/products/{q['id']}/ratings", json={"buy_again": True, "client_id": CID}, headers=H)
    assert r.status_code == 409


def test_client_id_format(logged_in):
    r = logged_in.post("/api/products", json={"name": "x", "client_id": "short"}, headers=H)
    assert r.status_code == 422
    r = logged_in.post("/api/products", json={"name": "x", "client_id": "a" * 65}, headers=H)
    assert r.status_code == 422


def test_concurrent_copy_returns_the_first(logged_in, settings, monkeypatch):
    # The first copy commits between the second copy's check and its insert.
    from buybutler import app as app_module

    p = make_product(logged_in)
    real = app_module._replayed
    calls = {"n": 0}

    def late(conn, user, table, client_id):
        calls["n"] += 1
        if table == "ratings" and calls["n"] == 1:
            with db.session(settings.database) as other:
                stamp = db.now()
                other.execute(
                    "INSERT INTO ratings (product_id, user_id, buy_again, rated_on, created_at, updated_at,"
                    " client_id) VALUES (?, 1, 1, '2026-10-17', ?, ?, ?)",
                    (p["id"], stamp, stamp, CID),
                )
            return None
        return real(conn, user, table, client_id)

    monkeypatch.setattr(app_module, "_replayed", late)
    r = logged_in.post(f"/api/products/{p['id']}/ratings", json={"buy_again": True, "client_id": CID}, headers=H)
    assert r.status_code == 200
    assert logged_in.get(f"/api/products/{p['id']}").json()["rating_count"] == 1


def test_households_cant_reuse_a_client_id(logged_in, settings):
    logged_in.post("/api/products", json={"name": "x", "client_id": CID}, headers=H)
    other = other_user_with_list(logged_in, settings)
    assert other.post("/api/products", json={"name": "y", "client_id": CID}, headers=H).status_code == 409


def test_offline_copy_holds_rated_products_of_the_list(logged_in, settings):
    rated = make_product(logged_in, name="Rated", barcode="4000000000002")
    rate(logged_in, rated["id"], buy_again=False, stars=2, reason="Too sweet")
    add_price(logged_in, rated["id"])
    make_product(logged_in, name="Not rated")
    r = logged_in.get("/api/offline")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    data = r.json()
    assert data["generated_at"].endswith("Z")
    [p] = data["products"]
    assert p["name"] == "Rated" and p["barcode"] == "4000000000002"
    assert p["rating"]["reason"] == "Too sweet" and p["rating"]["buy_again"] is False
    assert p["price"]["last"]["amount_cents"] > 0 and p["role"] == "owner"
    # Another user's list stays out.
    other = other_user_with_list(logged_in, settings)
    assert other.get("/api/offline").json()["products"] == []


def test_offline_copy_needs_login(client):
    assert client.get("/api/offline").status_code == 401


def test_service_worker_lists_the_app_shell(client):
    r = client.get("/sw.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert r.headers["cache-control"] == "no-cache"
    body = r.text
    assert "__FILES__" not in body and "__VERSION__" not in body
    assert '"/static/app.js"' in body and '"/"' in body
    assert "writer.js" not in body


def test_service_worker_changes_with_any_static_file(tmp_path, monkeypatch):
    import shutil

    from buybutler import app as app_module

    static = tmp_path / "static"
    shutil.copytree(app_module.STATIC_DIR, static)
    monkeypatch.setattr(app_module, "STATIC_DIR", static)
    before = app_module.service_worker()
    (static / "app.css").write_text((static / "app.css").read_text() + "\n/* changed */\n")
    assert app_module.service_worker() != before


def test_a_tiny_quantity_breaks_no_list(logged_in, settings):
    p = make_product(logged_in)
    for body in ({"amount_cents": 100, "quantity": 1e-19, "unit": "ml"},
                 {"amount_cents": 100, "quantity": 0.0009, "unit": "g"}):
        r = logged_in.post(f"/api/products/{p['id']}/ratings", json={"buy_again": True, "price": body}, headers=H)
        assert r.status_code == 422, body
    pr = add_price(logged_in, p["id"], amount_cents=10_000_000, quantity=0.001, unit="ml")
    assert pr["unit_price"] == {"amount_cents": 10_000_000_000_000, "per": "l"}
    assert logged_in.patch(f"/api/prices/{pr['id']}", json={"quantity": 1e-19}, headers=H).status_code == 422
    # A price stored before the limit doesn't break the lists either.
    with db.session(settings.database) as conn:
        conn.execute("UPDATE prices SET quantity = 1e-19 WHERE id = ?", (pr["id"],))
    assert logged_in.get("/api/products").status_code == 200
    assert logged_in.get("/api/offline").status_code == 200
    assert logged_in.get(f"/api/products/{p['id']}").json()["prices"][0]["unit_price"] is None


def test_the_list_says_when_there_are_more(logged_in, monkeypatch):
    from buybutler import app as app_module

    monkeypatch.setattr(app_module, "LIST_MAX", 2)
    for n in range(2):
        make_product(logged_in, name=f"P{n}", barcode=None)
    assert logged_in.get("/api/products").json()["more"] is False
    make_product(logged_in, name="P2", barcode=None)
    r = logged_in.get("/api/products").json()
    assert len(r["products"]) == 2 and r["more"] is True


def _pictures(settings, kind: str) -> list[str]:
    folder = settings.images / kind
    return sorted(f.name for f in folder.iterdir()) if folder.exists() else []


def test_parallel_uploads_leave_one_picture(logged_in, settings):
    p = make_product(logged_in)
    r = rate(logged_in, p["id"])
    targets = [f"/api/products/{p['id']}/image"] * 2 + [f"/api/ratings/{r['id']}/photo"] * 2
    results = while_locked(settings, *(
        lambda path=path: logged_in.put(path, content=JPEG, headers=H).status_code for path in targets))
    assert results == [200] * 4
    assert len(_pictures(settings, "products")) == 1 and len(_pictures(settings, "ratings")) == 1


def test_a_failed_upload_leaves_no_picture(logged_in, settings, monkeypatch):
    from buybutler import app as app_module

    p = make_product(logged_in)
    r = rate(logged_in, p["id"])

    def broken(*_args, **_kw):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(app_module, "_product_json", broken)
    monkeypatch.setattr(app_module, "_rating", broken)
    no_raise = TestClient(logged_in.app, raise_server_exceptions=False, cookies=logged_in.cookies)
    assert no_raise.put(f"/api/products/{p['id']}/image", content=JPEG, headers=H).status_code == 500
    assert no_raise.put(f"/api/ratings/{r['id']}/photo", content=JPEG, headers=H).status_code == 500
    assert _pictures(settings, "products") == [] and _pictures(settings, "ratings") == []
