import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import auth, rate_limits
from app.auth import COOKIE_NAME
from app.config import settings
from app.main import app
from app.models import LoginAttempt, RefreshToken, User
from app.security import digest, hash_password
from app.tokens import ALGORITHM

EMAIL, PASSWORD = "asha@alpha.example", "correct horse battery"
PASSWORD_HASH = hash_password(PASSWORD)
ORIGIN = {"Origin": "https://app.example.com"}


@pytest.fixture
def user(db, tenant):
    row = User(clinic_id=tenant.clinic_id, email=EMAIL, password_hash=PASSWORD_HASH, role="staff")
    db.add(row)
    db.commit()
    return row


@pytest.fixture
def browser(client):
    """HTTPS, because the cookie is Secure. It keeps cookies between requests."""
    return TestClient(app, base_url="https://testserver")


def from_ip(ip):
    return TestClient(app, client=(ip, 1234))


def login(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def browser_login(browser, headers=ORIGIN):
    body = {"email": EMAIL, "password": PASSWORD, "refresh_token_in": "cookie"}
    return browser.post("/auth/login", json=body, headers=headers)


def refresh(client, token):
    return client.post("/auth/refresh", json={"refresh_token": token})


def log_out_everywhere(client, access_token):
    """The simplest route that needs a user, so it also shows whether a token works."""
    headers = {"Authorization": f"Bearer {access_token}"}
    return client.post("/auth/logout-all", headers=headers).status_code


def claims_of(token):
    return jwt.decode(token, options={"verify_signature": False})


def test_login_returns_a_short_lived_access_token(client, db, user):
    response = login(client, email=" ASHA@Alpha.example ")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    body = response.json()
    claims = claims_of(body["access_token"])
    assert claims["sub"] == str(user.id)
    assert (claims["clinic_id"], claims["role"]) == (str(user.clinic_id), "staff")
    assert claims["exp"] - claims["iat"] == pytest.approx(15 * 60, abs=1)
    stored = db.scalar(select(RefreshToken))
    assert stored.token_hash == digest(body["refresh_token"]) != body["refresh_token"]
    assert stored.expires_at - stored.created_at == timedelta(days=7)


def test_login_failures_all_look_the_same(client, db, user):
    wrong_password = login(client, password="wrong")
    wrong_email = login(client, email="nobody@alpha.example")
    db.execute(update(User).values(is_active=False))
    db.commit()
    inactive = login(client)
    assert wrong_password.status_code == wrong_email.status_code == inactive.status_code == 401
    assert wrong_password.json() == wrong_email.json() == inactive.json()


def test_unknown_emails_still_check_a_password_hash(client, monkeypatch):
    checked = []
    real = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda *a: checked.append(a[0]) or real(*a))
    login(client, email="nobody@alpha.example")
    assert checked == [None]


def test_refresh_rotates_the_token(client, user):
    first = login(client).json()
    second = refresh(client, first["refresh_token"])
    assert second.status_code == 200
    assert second.json()["refresh_token"] != first["refresh_token"]
    assert refresh(client, second.json()["refresh_token"]).status_code == 200


def test_reusing_a_refresh_token_ends_that_login_only(client, user):
    stolen = login(client).json()["refresh_token"]
    other_login = login(client).json()["refresh_token"]
    current = refresh(client, stolen).json()["refresh_token"]
    assert refresh(client, stolen).status_code == 401
    assert refresh(client, current).status_code == 401  # the whole family is gone
    assert refresh(client, other_login).status_code == 200


def test_expired_unknown_and_missing_refresh_tokens_are_refused(client, db, user):
    token = login(client).json()["refresh_token"]
    db.execute(update(RefreshToken).values(expires_at=func.now()))
    db.commit()
    assert refresh(client, token).status_code == 401
    assert refresh(client, "dvr_unknown").status_code == 401
    assert client.post("/auth/refresh").status_code == 401
    assert client.post("/auth/logout").status_code == 401
    assert login(client).status_code == 200
    assert db.scalar(select(func.count()).select_from(RefreshToken)) == 1  # expired one is gone


def test_logout_ends_one_login(client, user):
    first, second = login(client).json(), login(client).json()
    body = {"refresh_token": first["refresh_token"]}
    assert client.post("/auth/logout", json=body).status_code == 204
    assert client.post("/auth/logout", json=body).status_code == 204  # safe to repeat
    assert refresh(client, first["refresh_token"]).status_code == 401
    assert refresh(client, second["refresh_token"]).status_code == 200


def test_logout_all_ends_every_login_at_once(client, user):
    first, second = login(client).json(), login(client).json()
    assert log_out_everywhere(client, first["access_token"]) == 204
    for old in (first, second):
        assert log_out_everywhere(client, old["access_token"]) == 401
        assert refresh(client, old["refresh_token"]).status_code == 401
    # A login straight afterwards works.
    assert log_out_everywhere(client, login(client).json()["access_token"]) == 204


def test_an_inactive_or_deleted_user_is_locked_out_at_once(client, db, user):
    tokens = login(client).json()
    db.execute(update(User).where(User.id == user.id).values(is_active=False))
    db.commit()
    assert log_out_everywhere(client, tokens["access_token"]) == 401
    assert refresh(client, tokens["refresh_token"]).status_code == 401
    db.execute(update(User).where(User.id == user.id).values(is_active=True))
    db.commit()
    tokens = login(client).json()
    db.execute(User.__table__.delete().where(User.id == user.id))
    db.commit()
    assert log_out_everywhere(client, tokens["access_token"]) == 401
    assert refresh(client, tokens["refresh_token"]).status_code == 401


@pytest.mark.parametrize(
    "change",
    [
        {"exp": datetime.now(UTC) - timedelta(seconds=1)},
        {"iss": "someone-else"},
        {"aud": "something-else"},
        {"sub": str(uuid.uuid4())},
        {"clinic_id": str(uuid.uuid4())},
        {"clinic_id": None},
        {"sub": "not-a-uuid"},
        {"role": None},
    ],
    ids=["expired", "issuer", "audience", "user", "clinic", "no-clinic", "bad-user", "no-role"],
)
def test_altered_claims_are_refused(client, user, change):
    claims = claims_of(login(client).json()["access_token"]) | change
    claims = {key: value for key, value in claims.items() if value is not None}
    forged = jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)
    assert log_out_everywhere(client, forged) == 401


def test_wrongly_signed_tokens_are_refused(client, user):
    token = login(client).json()["access_token"]
    claims = claims_of(token)
    for forged in (
        jwt.encode(claims, "x" * 64, algorithm=ALGORITHM),
        jwt.encode(claims, settings.jwt_secret, algorithm="HS384"),
        jwt.encode(claims, None, algorithm="none"),
        "nonsense",
    ):
        assert log_out_everywhere(client, forged) == 401
    assert log_out_everywhere(client, token) == 204


# Browser clients


def test_browsers_get_the_refresh_token_only_as_a_locked_down_cookie(browser, user):
    response = browser_login(browser)
    assert response.json()["refresh_token"] is None
    name, *attributes = response.headers["set-cookie"].split("; ")
    assert name.startswith(f"{COOKIE_NAME}=dvr_")
    assert {attribute.lower() for attribute in attributes} == {
        "httponly",
        "secure",
        "samesite=strict",
        "path=/auth",
        "max-age=604800",
    }

    old = browser.cookies[COOKIE_NAME]
    refreshed = browser.post("/auth/refresh", headers=ORIGIN)
    assert refreshed.status_code == 200 and refreshed.json()["refresh_token"] is None
    assert browser.cookies[COOKIE_NAME] != old
    assert browser.post("/auth/logout", headers=ORIGIN).status_code == 204
    assert COOKIE_NAME not in browser.cookies


@pytest.mark.parametrize(
    "headers",
    [{}, {"Origin": "null"}, {"Origin": "https://evil.example.com"}],
    ids=["missing", "null", "sibling-subdomain"],
)
def test_cookie_requests_from_other_origins_are_refused(browser, db, user, headers):
    assert browser_login(browser, headers).status_code == 403
    assert browser_login(browser).status_code == 200
    for path in ("/auth/refresh", "/auth/logout"):
        response = browser.post(path, headers=headers)
        assert response.status_code == 403
        assert "set-cookie" not in response.headers
    token = db.scalar(select(RefreshToken))
    assert token.used_at is None and token.revoked_at is None  # nothing happened
    assert browser.post("/auth/refresh", headers=ORIGIN).status_code == 200


def test_the_cookie_is_not_a_credential_for_anything_else(browser, user):
    browser_login(browser)
    assert browser.post("/auth/logout-all", headers=ORIGIN).status_code == 401


# Rate limits


def test_five_failures_block_that_email_and_address_only(client, db, user):
    attacker, owner = from_ip("203.0.113.1"), from_ip("203.0.113.2")
    for _ in range(5):
        assert login(attacker, password="guess").status_code == 401
    blocked = login(attacker)  # even with the right password
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= 15 * 60
    assert login(attacker, email="other@alpha.example").status_code == 401
    assert login(owner).status_code == 200
    assert login(attacker).status_code == 429  # the owner's success does not help the attacker

    db.execute(update(LoginAttempt).values(created_at=func.now() - timedelta(minutes=16)))
    db.commit()
    assert login(attacker).status_code == 200


def test_success_clears_earlier_failures(client, user):
    for _ in range(3):
        for _ in range(4):
            assert login(client, password="typo").status_code == 401
        assert login(client).status_code == 200


def test_total_limits_per_email_and_per_address(client, db, user):
    def fill(count, **fields):
        db.execute(LoginAttempt.__table__.delete())
        for n in range(count):
            db.add(LoginAttempt(**({"email_hash": str(n), "ip": f"198.51.100.{n}"} | fields)))
        db.commit()

    here = from_ip("203.0.113.9")
    for shared in ({"email_hash": digest(EMAIL)}, {"ip": "203.0.113.9"}):
        fill(29, **shared)
        assert login(here).status_code == 200
        fill(30, **shared)
        assert login(here).status_code == 429
    assert login(from_ip("203.0.113.10")).status_code == 200


def test_unknown_emails_are_limited_like_known_ones(client):
    codes = [login(client, email="nobody@alpha.example").status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_ipv6_addresses_count_by_network():
    network = rate_limits.client_network
    assert network("2001:db8:1:2::1") == network("2001:db8:1:2:ffff::9") == "2001:db8:1:2::/64"
    assert network("2001:db8:1:3::1") != network("2001:db8:1:2::1")
    assert network("::ffff:203.0.113.1") == network("203.0.113.1") == "203.0.113.1"
