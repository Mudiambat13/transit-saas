"""Double authentification TOTP : activation, connexion en deux étapes, codes de secours, imposition par la compagnie."""
import time

import pyotp
import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts import twofactor
from apps.accounts.models import Role, User
from tests.conftest import make_user

PW = "Passw0rd!x"
BASE = "/api/v1/auth/"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def _code(secret, offset=0):
    return pyotp.TOTP(secret).at(int(time.time()) + offset * 30)


def _login(email, password=PW):
    c = APIClient()
    return c, c.post(BASE + "login/", {"email": email, "password": password}, format="json")


def _enable(world):
    """Active la 2FA pour l'admin ; renvoie (secret, codes de secours)."""
    c = world.admin_c
    secret = c.post(BASE + "2fa/setup/").json()["secret"]
    r = c.post(BASE + "2fa/enable/", {"code": _code(secret)}, format="json")
    assert r.status_code == 200, r.content
    return secret, r.json()["recovery_codes"]


def test_setup_gives_qr_and_secret_is_stored_encrypted(world_a):
    r = world_a.admin_c.post(BASE + "2fa/setup/")
    body = r.json()
    assert r.status_code == 200 and body["qr"].startswith("data:image/png;base64,") and body["otpauth_uri"].startswith("otpauth://totp/")
    stored = User.objects.get(pk=world_a.admin.pk).totp_secret
    assert body["secret"] not in stored and twofactor.decrypt_secret(stored) == body["secret"]
    assert world_a.admin_c.get(BASE + "2fa/").json()["enabled"] is False  # pas actif tant que le code n'est pas confirmé


def test_enable_requires_a_valid_code(world_a):
    world_a.admin_c.post(BASE + "2fa/setup/")
    r = world_a.admin_c.post(BASE + "2fa/enable/", {"code": "000000"}, format="json")
    assert r.status_code == 400
    assert User.objects.get(pk=world_a.admin.pk).totp_enabled is False


def test_login_needs_the_second_step_once_enabled(world_a):
    secret, _ = _enable(world_a)
    c, r = _login(world_a.admin.email)
    body = r.json()
    assert r.status_code == 200 and body["mfa_required"] is True and "access" not in body  # aucun jeton avant le code
    bad = c.post(BASE + "login/mfa/", {"mfa_token": body["mfa_token"], "code": "123456"}, format="json")
    assert bad.status_code == 401 and bad.json()["code"] == "invalid_code"
    # Le code accepté à l'activation est consommé : on prend le pas suivant (fenêtre ±1).
    ok = c.post(BASE + "login/mfa/", {"mfa_token": body["mfa_token"], "code": _code(secret, +1)}, format="json")
    assert ok.status_code == 200 and ok.json()["access"] and ok.json()["user"]["two_factor_enabled"] is True


def test_a_code_cannot_be_replayed(world_a):
    secret, _ = _enable(world_a)
    code = _code(secret, +1)
    _, r1 = _login(world_a.admin.email)
    assert APIClient().post(BASE + "login/mfa/", {"mfa_token": r1.json()["mfa_token"], "code": code}, format="json").status_code == 200
    _, r2 = _login(world_a.admin.email)
    again = APIClient().post(BASE + "login/mfa/", {"mfa_token": r2.json()["mfa_token"], "code": code}, format="json")
    assert again.status_code == 401


def test_mfa_token_is_not_an_access_token_and_other_users_cannot_reuse_it(world_a):
    _enable(world_a)
    _, r = _login(world_a.admin.email)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["mfa_token"])
    assert c.get("/api/v1/auth/me/").status_code == 401
    assert APIClient().post(BASE + "login/mfa/", {"mfa_token": "forgé", "code": "123456"}, format="json").status_code == 401


def test_recovery_code_works_once(world_a):
    _, codes = _enable(world_a)
    _, r = _login(world_a.admin.email)
    ok = APIClient().post(BASE + "login/mfa/", {"mfa_token": r.json()["mfa_token"], "code": codes[0]}, format="json")
    assert ok.status_code == 200 and ok.json()["recovery_codes_left"] == 9
    _, r2 = _login(world_a.admin.email)
    reuse = APIClient().post(BASE + "login/mfa/", {"mfa_token": r2.json()["mfa_token"], "code": codes[0]}, format="json")
    assert reuse.status_code == 401
    assert all(c not in str(User.objects.get(pk=world_a.admin.pk).recovery_code_hashes) for c in codes)  # stockés hachés


def test_second_step_is_locked_after_repeated_failures(world_a, settings):
    _enable(world_a)
    _, r = _login(world_a.admin.email)
    tok = r.json()["mfa_token"]
    c = APIClient()
    for _ in range(settings.LOGIN_MAX_FAILURES):
        assert c.post(BASE + "login/mfa/", {"mfa_token": tok, "code": "111111"}, format="json").status_code == 401
    assert c.post(BASE + "login/mfa/", {"mfa_token": tok, "code": "111111"}, format="json").status_code == 429


def test_enabling_closes_other_sessions_and_disabling_needs_password_and_code(world_a):
    old = APIClient()
    old.credentials(HTTP_AUTHORIZATION="Bearer " + _login(world_a.admin.email)[1].json()["access"])
    secret = world_a.admin_c.post(BASE + "2fa/setup/").json()["secret"]
    en = world_a.admin_c.post(BASE + "2fa/enable/", {"code": _code(secret)}, format="json").json()
    assert old.get(BASE + "me/").status_code == 401  # l'ancienne session est fermée
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION="Bearer " + en["access"])
    assert c.post(BASE + "2fa/disable/", {"password": "mauvais", "code": _code(secret, +1)}, format="json").status_code == 400
    assert c.post(BASE + "2fa/disable/", {"password": PW, "code": "000000"}, format="json").status_code == 400
    assert c.post(BASE + "2fa/disable/", {"password": PW, "code": _code(secret, +1)}, format="json").status_code == 200
    u = User.objects.get(pk=world_a.admin.pk)
    assert not u.totp_enabled and u.totp_secret == "" and u.recovery_code_hashes == []


def _real_client(email):
    c, r = _login(email)
    c.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
    return c


def test_company_can_require_2fa_for_managers(world_a):
    r = world_a.admin_c.patch("/api/v1/company/profile/", {"settings": {"require_2fa": True}}, format="json")
    assert r.status_code == 200
    admin = _real_client(world_a.admin.email)  # vraie session JWT (force_authenticate contourne l'authentification)
    blocked = admin.get("/api/v1/trips/")
    assert blocked.status_code == 403 and blocked.json()["code"] == "two_factor_required"
    assert admin.get(BASE + "me/").json()["two_factor_required"] is True
    # Les agents de guichet ne sont pas concernés.
    assert _real_client(world_a.seller.email).get("/api/v1/trips/").status_code == 200
    secret = admin.post(BASE + "2fa/setup/").json()["secret"]
    en = admin.post(BASE + "2fa/enable/", {"code": _code(secret)}, format="json")
    assert en.status_code == 200
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION="Bearer " + en.json()["access"])
    assert c.get("/api/v1/trips/").status_code == 200
    # Imposée : impossible de la retirer.
    assert c.post(BASE + "2fa/disable/", {"password": PW, "code": _code(secret, +1)}, format="json").status_code == 400


def test_admin_can_reset_a_colleagues_2fa_but_a_manager_cannot(world_a):
    seller = world_a.seller
    c = world_a.seller_c
    secret = c.post(BASE + "2fa/setup/").json()["secret"]
    assert c.post(BASE + "2fa/enable/", {"code": _code(secret)}, format="json").status_code == 200
    r = world_a.admin_c.post(f"/api/v1/users/{seller.pk}/reset-2fa/")
    assert r.status_code == 200
    u = User.objects.get(pk=seller.pk)
    assert not u.totp_enabled and u.totp_secret == ""
    assert _login(seller.email)[1].json().get("mfa_required") is None  # se reconnecte avec le seul mot de passe
    mgr = make_user(world_a.tenant, Role.AGENCY_MANAGER, "m@a.test", agency=world_a.agency)
    from tests.conftest import client_for
    assert client_for(mgr).post(f"/api/v1/users/{seller.pk}/reset-2fa/").status_code == 403
