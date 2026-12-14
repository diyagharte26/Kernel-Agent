"""Accounts: passwords, sessions that can be ended, links that work once, Google, invitations."""
from __future__ import annotations

import base64
import json
import re
import time

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from engine import accounts as accounts_module
from engine.accounts import GoogleVerifier, hash_password, outdated, verify_password

TOKEN = {"Authorization": "Bearer test-token"}
WEB = {"X-SysPilot-Client": "web"}
CLIENT_ID = "123-abc.apps.googleusercontent.com"
GOOD = "correct horse battery"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class FakeGoogle:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    async def keys(self) -> list[dict]:
        n = self.key.public_key().public_numbers()
        return [{"kty": "RSA", "kid": "k1", "n": b64(n.n.to_bytes(256, "big")), "e": b64(n.e.to_bytes(3, "big"))}]

    def credential(self, email="ann@gmail.com", sub="g-1", **claims) -> str:
        head = b64(json.dumps({"alg": "RS256", "kid": "k1"}).encode())
        body = b64(json.dumps({"iss": "https://accounts.google.com", "aud": CLIENT_ID, "exp": time.time() + 600, "sub": sub, "email": email,
                               "email_verified": True, "name": "Ann", **claims}).encode())
        return f"{head}.{body}.{b64(self.key.sign(f'{head}.{body}'.encode(), padding.PKCS1v15(), hashes.SHA256()))}"


@pytest.fixture
def google(engine):
    fake = FakeGoogle()
    engine.platform.db.set_setting("google", {"client_id": CLIENT_ID, "allowed": ["@corp.example"], "role": "viewer"})
    engine.accounts._google = GoogleVerifier(CLIENT_ID, fake.keys)
    return fake


def link(mail: dict) -> tuple[str, str]:
    purpose, token = re.search(r"/#(\w+)=(\S+)", mail["text"]).groups()
    return purpose, token


def bearer(reply) -> dict:
    return {"Authorization": f"Bearer {reply.json()['token']}"}


def login(client, email="ann@example.com", password=GOOD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_passwords_are_stored_as_salted_scrypt_hashes_and_weaker_ones_are_renewed(client, engine, monkeypatch):
    stored = hash_password("s3cret pass")
    assert stored.startswith("scrypt$") and "s3cret" not in stored and stored != hash_password("s3cret pass")
    assert verify_password("s3cret pass", stored) and not verify_password("other", stored) and not verify_password("x", "junk")
    engine.accounts.create("ann@example.com", "Ann", GOOD, verified=True)
    monkeypatch.setitem(accounts_module._SCRYPT, "n", 2 ** 13)
    old = engine.platform.db.get_user_by_email("ann@example.com")["password_hash"]
    assert outdated(old) and login(client).status_code == 200
    assert not outdated(engine.platform.db.get_user_by_email("ann@example.com")["password_hash"])


def test_the_first_account_needs_the_engine_token_and_runs_the_installation(client, engine):
    body = {"email": "admin", "password": GOOD}
    assert client.post("/api/auth/signup", json=body).status_code == 403
    assert client.post("/api/auth/signup", json={**body, "engine_token": "wrong"}).status_code == 403
    made = client.post("/api/auth/signup", json={**body, "engine_token": "test-token"})
    assert made.status_code == 200 and made.json()["user"]["role"] == "owner" and made.json()["user"]["platform_admin"]
    assert "password" not in json.dumps(made.json()["user"]).replace("has_password", "")
    me = client.get("/api/auth/me", headers=bearer(made)).json()
    assert me["via"] == "account" and me["user"]["email"] == "admin" and "members" in me["user"]["permissions"]


@pytest.mark.parametrize("password", ["short", "aaaaaaaaaaaa", "password123", "Password123!!", "annabelle2024"])
def test_weak_passwords_are_refused(client, password):
    reply = client.post("/api/auth/signup", json={"email": "annabelle@example.com", "password": password, "engine_token": "test-token"})
    assert reply.status_code == 422 and "password" in reply.json()["detail"].lower()


def test_failed_sign_ins_say_nothing_about_the_account_and_are_limited(client, engine):
    engine.accounts.create("ann@example.com", "Ann", GOOD, verified=True)
    wrong, unknown = login(client, password="nope"), login(client, "nobody@example.com", "nope")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json()["detail"] == unknown.json()["detail"]
    for _ in range(7):
        login(client, password="nope")
    blocked = login(client)                                     # even with the right password, for a while
    assert blocked.status_code == 429
    assert [a["action"] for a in engine.db.list_audit()].count("auth.sign_in_failed") == 8


# ── sessions ───────────────────────────────────────────────────────────────

def test_the_refresh_token_is_out_of_reach_of_scripts_and_only_its_hash_is_stored(client, engine):
    engine.accounts.create("ann@example.com", "Ann", GOOD, verified=True)
    reply = login(client)
    cookie = reply.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/auth" in cookie
    value = client.cookies.get("syspilot_refresh")
    assert value not in reply.text
    rows = engine.platform.db._all("SELECT * FROM auth_sessions")
    assert value.split(".")[1] not in str(rows) and reply.json()["token"] not in str(rows)


def test_refresh_tokens_rotate_and_a_stolen_one_ends_the_session(client, engine, monkeypatch):
    engine.accounts.create("ann@example.com", "Ann", GOOD, verified=True)
    access = bearer(login(client))
    stolen = client.cookies.get("syspilot_refresh")
    assert client.post("/api/auth/refresh").status_code == 403                                  # another site cannot add the header
    again = client.post("/api/auth/refresh", headers=WEB)
    assert again.status_code == 200 and client.cookies.get("syspilot_refresh") != stolen

    def present(value):
        client.cookies.clear()
        return client.post("/api/auth/refresh", headers={**WEB, "Cookie": f"syspilot_refresh={value}"})

    assert present(stolen).status_code == 200                   # a second tab a moment later is not an attack
    monkeypatch.setattr(accounts_module, "REFRESH_GRACE", -1)
    assert present(stolen).status_code == 401                   # but later it is, and the session ends for everybody
    assert client.get("/api/auth/me", headers=access).status_code == 401
    assert "auth.refresh_token_reused" in [a["action"] for a in engine.db.list_audit()]


def test_signing_out_a_changed_role_and_a_disabled_account_count_at_once(client, engine, person):
    ann = person("ann", "admin")
    assert ann("GET", "/api/users").status_code == 200
    engine.platform.db.update_user(ann.user["id"], role="viewer")
    assert ann("GET", "/api/users").status_code == 403
    engine.platform.db.update_user(ann.user["id"], disabled=True)
    assert ann("GET", "/api/status").status_code == 401 and login(client).status_code == 403

    engine.platform.db.update_user(ann.user["id"], disabled=False)
    access = bearer(login(client))
    assert client.post("/api/auth/logout", headers=WEB).status_code == 200
    assert client.get("/api/auth/me", headers=access).status_code == 401
    assert client.post("/api/auth/refresh", headers=WEB).status_code == 401


def test_an_access_token_cannot_be_made_up_or_used_after_its_time(client, engine, person, monkeypatch):
    ann = person("ann")
    token = ann.headers["Authorization"][7:]
    body, mac = token[4:].split(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=="))
    forged = b64(json.dumps({**claims, "e": claims["e"] + 99999}).encode())
    for bad in (f"spa_{forged}.{mac}", token[:-2] + "xx", "spa_", "spa_a.b", "sps_old", ""):
        assert client.get("/api/status", headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    real = time.time
    monkeypatch.setattr(accounts_module.time, "time", lambda: real() + 16 * 60)
    assert ann("GET", "/api/status").status_code == 401


def test_a_person_sees_and_ends_their_own_sessions(client, engine, person):
    ann, bob = person("ann"), person("bob")
    other = engine.accounts.start_session(engine.platform.db.get_user(ann.user["id"]), "10.1.2.3", "Firefox")[0]["token"]
    listed = ann("GET", "/api/auth/sessions").json()
    assert len(listed) == 2 and sum(s["current"] for s in listed) == 1 and "10.1.2.3" in str(listed) and "hash" not in str(listed)
    theirs = bob("GET", "/api/auth/sessions").json()[0]["id"]
    assert ann("DELETE", f"/api/auth/sessions/{theirs}").json() == {"ended": 0} and bob("GET", "/api/auth/me").status_code == 200
    assert ann("DELETE", "/api/auth/sessions/others").json() == {"ended": 1}
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    assert ann("GET", "/api/auth/me").status_code == 200


def test_changing_the_password_needs_the_current_one_and_ends_other_sessions(client, engine, person):
    ann = person("ann")
    other = engine.accounts.start_session(engine.platform.db.get_user(ann.user["id"]))[0]["token"]
    assert ann("POST", "/api/auth/password", {"current": "wrong", "new": "another long phrase"}).status_code == 403
    assert ann("POST", "/api/auth/password", {"current": GOOD, "new": "another long phrase"}).status_code == 200
    assert ann("GET", "/api/auth/me").status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    assert login(client).status_code == 401 and login(client, password="another long phrase").status_code == 200
    assert client.post("/api/auth/password", headers=TOKEN, json={"new": "another long phrase"}).status_code == 400


# ── registration, verification, recovery ───────────────────────────────────

def test_open_registration_founds_a_separate_organisation_after_the_address_is_verified(client, engine, outbox):
    body = {"email": "eve@startup.example", "name": "Eve", "password": GOOD, "organisation": "Startup"}
    assert client.post("/api/auth/register", json=body).status_code == 403                      # closed unless switched on
    engine.platform.settings.open_signup = True
    assert client.post("/api/auth/register", json=body).json() == {"sent": True}
    assert engine.platform.db.get_user_by_email("eve@startup.example") is None and login(client, "eve@startup.example").status_code == 401
    purpose, token = link(outbox[-1])
    assert purpose == "register" and outbox[-1]["to"] == ["eve@startup.example"] and GOOD not in str(outbox)
    assert client.post("/api/auth/verify", json={"purpose": purpose, "token": token}).status_code == 200
    assert client.post("/api/auth/verify", json={"purpose": purpose, "token": token}).status_code == 410     # works once
    eve = bearer(login(client, "eve@startup.example"))
    assert client.get("/api/hosts", headers=eve).json() == []                                    # nothing of the first organisation
    org = client.get("/api/org", headers=eve).json()
    assert org["name"] == "Startup" and org["private_network"] is False
    assert client.get("/api/platform", headers=eve).status_code == 403
    # Registering an address that has an account looks the same from outside; its owner is told.
    assert client.post("/api/auth/register", json=body).json() == {"sent": True}
    assert "already have" in outbox[-1]["subject"]


def test_an_account_made_for_somebody_must_verify_its_address_before_the_first_sign_in(client, engine, person, outbox):
    boss = person("boss", "admin")
    assert boss("POST", "/api/users", {"email": "ann@example.com", "password": GOOD, "role": "operator"}).status_code == 200
    refused = login(client)
    assert refused.status_code == 403 and refused.json()["code"] == "unverified"
    first = link(outbox[-1])[1]
    assert client.post("/api/auth/verify/resend", json={"email": "ann@example.com", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/verify/resend", json={"email": "ann@example.com", "password": GOOD}).status_code == 200
    assert client.post("/api/auth/verify", json={"purpose": "verify", "token": first}).status_code == 410    # replaced by the newer one
    assert client.post("/api/auth/verify", json={"purpose": "verify", "token": link(outbox[-1])[1]}).status_code == 200
    assert login(client).status_code == 200


def test_a_forgotten_password_is_replaced_with_a_link_that_works_once(client, engine, person, outbox):
    ann = person("ann")
    assert client.post("/api/auth/forgot", json={"email": "nobody@example.com"}).json() == {"sent": True} and outbox == []
    assert client.post("/api/auth/forgot", json={"email": "ann@example.com"}, headers={"Host": "evil.example"}).json() == {"sent": True}
    assert "evil.example" not in outbox[-1]["text"]             # the address in the mail does not come from the request
    purpose, token = link(outbox[-1])
    assert purpose == "reset" and token not in str(engine.platform.db._all("SELECT * FROM auth_tokens"))
    assert client.post("/api/auth/reset", json={"token": token, "password": "short"}).status_code == 422
    assert client.post("/api/auth/reset", json={"token": token, "password": "another long phrase"}).status_code == 200
    assert client.post("/api/auth/reset", json={"token": token, "password": "yet another phrase"}).status_code == 410
    assert ann("GET", "/api/auth/me").status_code == 401 and login(client, password="another long phrase").status_code == 200


def test_a_new_address_takes_effect_when_it_is_confirmed_and_the_old_one_is_told(client, engine, person, outbox):
    ann = person("ann")
    assert ann("POST", "/api/auth/email", {"email": "ann@new.example", "password": "wrong"}).status_code == 403
    assert ann("POST", "/api/auth/email", {"email": "ann@new.example", "password": GOOD}).status_code == 200
    assert [m["to"][0] for m in outbox] == ["ann@new.example", "ann@example.com"]
    assert ann("GET", "/api/auth/me").json()["user"]["email"] == "ann@example.com"
    assert client.post("/api/auth/verify", json={"purpose": "email", "token": link(outbox[0])[1]}).status_code == 200
    assert login(client).status_code == 401 and login(client, "ann@new.example").status_code == 200


# ── invitations and members ────────────────────────────────────────────────

def test_an_invitation_gives_the_role_it_names_and_never_more_than_the_inviter_has(client, engine, person):
    boss = person("boss", "admin")
    assert boss("POST", "/api/invites", {"email": "x@example.com", "role": "owner"}).status_code == 403
    made = boss("POST", "/api/invites", {"email": "new@example.com", "role": "operator"}).json()
    assert made["mailed"] is False and "/#invite=" in made["link"]                                # without a mail server the inviter passes it on
    token = made["link"].split("=", 1)[1]
    assert client.post("/api/auth/invitation", json={"token": token}).json()["email"] == "new@example.com"
    joined = client.post("/api/auth/accept", json={"token": token, "name": "New", "password": GOOD})
    assert joined.status_code == 200 and joined.json()["user"]["role"] == "operator" and not joined.json()["user"]["verified"]
    assert client.post("/api/auth/accept", json={"token": token, "name": "X", "password": GOOD}).status_code == 410


def test_members_are_managed_only_from_above_and_an_owner_always_remains(client, engine, person):
    owner, admin, op = person("owner", "owner"), person("admin1", "admin"), person("op")
    assert op("GET", "/api/users").status_code == 403
    assert admin("PATCH", f"/api/users/{owner.user['id']}", {"role": "viewer"}).status_code == 403
    assert admin("PATCH", f"/api/users/{op.user['id']}", {"role": "owner"}).status_code == 403
    assert admin("PATCH", f"/api/users/{admin.user['id']}", {"role": "viewer"}).status_code == 409        # nobody changes themselves
    assert admin("POST", f"/api/users/{owner.user['id']}/recover").status_code == 403                  # a recovery link would be a takeover
    assert admin("PATCH", f"/api/users/{op.user['id']}", {"disabled": True}).status_code == 200
    assert op("GET", "/api/auth/me").status_code == 401
    assert client.patch(f"/api/users/{owner.user['id']}", headers=TOKEN, json={"disabled": True}).status_code == 409
    assert client.delete(f"/api/users/{owner.user['id']}", headers=TOKEN).status_code == 409
    root = person("root", "owner", platform_admin=True)
    assert owner("DELETE", f"/api/users/{root.user['id']}").status_code == 403                       # runs the installation


# ── Google ─────────────────────────────────────────────────────────────────

def test_google_signs_in_who_is_allowed_and_nobody_else(client, engine, google):
    def enter(**kw):
        return client.post("/api/auth/google", json={"credential": google.credential(**kw)})

    assert client.get("/api/auth/config").json()["google_client_id"] == CLIENT_ID
    assert enter(email="stranger@gmail.com").status_code == 403
    allowed = enter(email="ann@corp.example", sub="g-2", hd="corp.example")
    assert allowed.status_code == 200 and allowed.json()["user"]["role"] == "viewer" and allowed.json()["user"]["verified"]
    assert enter(email="ann@corp.example", sub="g-2").json()["user"]["id"] == allowed.json()["user"]["id"]


@pytest.mark.parametrize("claims", [{"aud": "someone-else"}, {"iss": "https://evil.example"}, {"exp": 1}, {"email_verified": False}])
def test_a_google_token_that_is_not_for_us_is_refused(client, google, claims):
    assert client.post("/api/auth/google", json={"credential": google.credential(email="a@corp.example", **claims)}).status_code == 401


def test_a_google_token_with_a_wrong_signature_is_refused(client, google):
    assert client.post("/api/auth/google", json={"credential": FakeGoogle().credential(email="a@corp.example")}).status_code == 401


def test_google_joins_an_existing_account_only_when_google_speaks_for_the_address(client, engine, google):
    engine.accounts.create("ann@gmail.com", "Ann", GOOD, verified=True)
    engine.accounts.create("bob@other.example", "Bob", GOOD, verified=True)
    assert client.post("/api/auth/google", json={"credential": google.credential("ann@gmail.com", "g-1")}).status_code == 200
    assert client.post("/api/auth/google", json={"credential": google.credential("bob@other.example", "g-9")}).status_code == 403
    bob = bearer(login(client, "bob@other.example"))                                              # he connects it from inside
    assert client.post("/api/auth/google/link", headers=bob, json={"credential": google.credential("bob@other.example", "g-9")}).json()["google"]
    assert client.post("/api/auth/google", json={"credential": google.credential("bob@other.example", "g-9")}).status_code == 200
    assert client.post("/api/auth/google/link", headers=bob, json={"credential": google.credential("ann@gmail.com", "g-1")}).status_code == 409


def test_a_password_somebody_set_for_an_unverified_address_dies_when_its_owner_comes_with_google(client, engine, google):
    engine.accounts.create("ann@gmail.com", "Mallory", GOOD)
    assert client.post("/api/auth/google", json={"credential": google.credential("ann@gmail.com", "g-1")}).status_code == 200
    assert login(client, "ann@gmail.com").status_code == 401
