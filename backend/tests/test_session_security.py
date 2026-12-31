"""Sécurité des sessions : mot de passe provisoire, fermeture des sessions, verrouillage de compte."""
import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import Role
from tests.conftest import make_user

PW = "Str0ng!Passw0rd"
U = "/api/v1/users/"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def login(email, password):
    c = APIClient()
    r = c.post("/api/v1/auth/login/", {"email": email, "password": password}, format="json")
    if r.status_code == 200:
        c.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
    return c, r


def test_provisional_password_must_be_replaced_before_anything_else(world_a):
    assert world_a.admin_c.post(U, {"email": "n@a.test", "full_name": "N", "role": Role.BOARDING_AGENT, "password": PW}, format="json").status_code == 201
    c, r = login("n@a.test", PW)
    assert r.json()["user"]["must_change_password"] is True
    blocked = c.get("/api/v1/trips/")
    assert blocked.status_code == 403 and blocked.json()["code"] == "password_change_required"
    assert c.get("/api/v1/auth/me/").status_code == 200  # le client peut savoir où il en est
    ch = c.post("/api/v1/auth/change-password/", {"current_password": PW, "new_password": "N3w!Passw0rdx"}, format="json")
    assert ch.status_code == 200
    c.credentials(HTTP_AUTHORIZATION="Bearer " + ch.json()["access"])  # nouveaux jetons fournis
    assert c.get("/api/v1/trips/").status_code == 200
    assert c.get("/api/v1/auth/me/").json()["must_change_password"] is False


def test_changing_password_closes_other_sessions(world_a):
    world_a.admin_c.post(U, {"email": "n@a.test", "full_name": "N", "role": Role.BOARDING_AGENT, "password": PW}, format="json")
    phone, r = login("n@a.test", PW)
    old_refresh = r.json()["refresh"]
    ch = phone.post("/api/v1/auth/change-password/", {"current_password": PW, "new_password": "N3w!Passw0rdx"}, format="json")
    other, _ = login("n@a.test", "N3w!Passw0rdx")           # un autre appareil, connecté après
    assert other.get("/api/v1/trips/").status_code == 200
    assert APIClient().post("/api/v1/auth/refresh/", {"refresh": old_refresh}, format="json").status_code == 401  # ancienne session morte
    stale = APIClient(); stale.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
    assert stale.get("/api/v1/auth/me/").status_code == 401
    assert ch.json()["access"] != r.json()["access"]


def test_admin_reset_closes_sessions_and_forces_change(world_a):
    seller_pw = "Sell3r!Passw0rd"
    world_a.admin_c.patch(f"{U}{world_a.seller.id}/", {"password": seller_pw, "agency": world_a.agency.id}, format="json")
    c, r = login(world_a.seller.email, seller_pw)
    old_access, old_refresh = r.json()["access"], r.json()["refresh"]
    world_a.admin_c.patch(f"{U}{world_a.seller.id}/", {"password": "An0ther!Passw0rd", "agency": world_a.agency.id}, format="json")  # nouvelle réinitialisation
    assert APIClient().post("/api/v1/auth/refresh/", {"refresh": old_refresh}, format="json").status_code == 401
    d = APIClient(); d.credentials(HTTP_AUTHORIZATION="Bearer " + old_access)
    assert d.get("/api/v1/auth/me/").status_code == 401
    assert login(world_a.seller.email, "An0ther!Passw0rd")[1].json()["user"]["must_change_password"] is True


def test_deactivation_kills_existing_sessions(world_a):
    world_a.admin_c.patch(f"{U}{world_a.seller.id}/", {"password": PW, "agency": world_a.agency.id}, format="json")
    c, r = login(world_a.seller.email, PW)
    assert world_a.admin_c.delete(f"{U}{world_a.seller.id}/").status_code == 204
    assert APIClient().post("/api/v1/auth/refresh/", {"refresh": r.json()["refresh"]}, format="json").status_code == 401
    assert c.get("/api/v1/auth/me/").status_code == 401


def test_refresh_still_works_for_a_healthy_session(world_a):
    world_a.admin_c.patch(f"{U}{world_a.seller.id}/", {"password": PW, "agency": world_a.agency.id}, format="json")
    world_a.seller.refresh_from_db()
    c, r = login(world_a.seller.email, PW)
    c.post("/api/v1/auth/change-password/", {"current_password": PW, "new_password": "N3w!Passw0rdx"}, format="json")
    _, r2 = login(world_a.seller.email, "N3w!Passw0rdx")
    rf = APIClient().post("/api/v1/auth/refresh/", {"refresh": r2.json()["refresh"]}, format="json")
    assert rf.status_code == 200 and rf.json()["access"] and rf.json()["refresh"]
    assert APIClient().post("/api/v1/auth/refresh/", {"refresh": "n-importe-quoi"}, format="json").status_code == 401


def test_account_is_locked_after_repeated_failures(world_a, settings):
    settings.LOGIN_MAX_FAILURES = 3
    for _ in range(3):
        assert login(world_a.admin.email, "faux")[1].status_code == 401
    r = login(world_a.admin.email, "Passw0rd!x")[1]
    assert r.status_code == 429 and r.json()["code"] == "locked"  # même avec le bon mot de passe
    cache.clear()
    assert login(world_a.admin.email, "Passw0rd!x")[1].status_code in (200, 401)
