"""Double authentification par code à usage unique (TOTP, RFC 6238) + codes de secours."""
import base64
import hashlib
import hmac
import secrets
import time

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core import signing

from .models import Role

ISSUER = "Transit SaaS"
STEP = 30
RECOVERY_COUNT = 10
MFA_TOKEN_SECONDS = 300
_SALT = "transit.mfa.login"
TWO_FACTOR_PATH_PREFIX = "/api/v1/auth/2fa/"
# Rôles d'encadrement : la compagnie peut leur imposer la double authentification (réglage `require_2fa`).
ENFORCEABLE_ROLES = {Role.COMPANY_ADMIN, Role.AGENCY_MANAGER}


def _fernet():
    key = base64.urlsafe_b64encode(hashlib.sha256(("totp:" + settings.SECRET_KEY).encode()).digest())
    return Fernet(key)


def new_secret():
    return pyotp.random_base32()


def encrypt_secret(secret):
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(stored):
    try:
        return _fernet().decrypt(stored.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def provisioning_uri(user, secret):
    return pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=ISSUER)


def _normalize(code):
    return "".join(ch for ch in str(code or "") if ch.isalnum()).lower()


def check_totp(user, code, *, consume=True):
    """Vrai si `code` est valide (fenêtre ±1 pas) et pas déjà utilisé. Enregistre le pas pour empêcher le rejeu."""
    code = _normalize(code)
    secret = decrypt_secret(user.totp_secret)
    if not secret or len(code) != 6 or not code.isdigit():
        return False
    totp = pyotp.TOTP(secret, interval=STEP)
    now_step = int(time.time()) // STEP
    for step in (now_step, now_step - 1, now_step + 1):
        if step > user.totp_last_step and hmac.compare_digest(totp.at(step * STEP), code):
            if consume:
                user.totp_last_step = step
                user.save(update_fields=["totp_last_step"])
            return True
    return False


def _hash_recovery(code):
    return hmac.new(settings.SECRET_KEY.encode(), _normalize(code).encode(), hashlib.sha256).hexdigest()


def generate_recovery_codes(user):
    """Remplace les codes de secours ; renvoie les codes en clair (affichés une seule fois)."""
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = secrets.token_hex(5)
        codes.append(f"{raw[:5]}-{raw[5:]}")
    user.recovery_code_hashes = [_hash_recovery(c) for c in codes]
    user.save(update_fields=["recovery_code_hashes"])
    return codes


def use_recovery_code(user, code):
    h = _hash_recovery(code)
    if not _normalize(code) or h not in user.recovery_code_hashes:
        return False
    user.recovery_code_hashes = [x for x in user.recovery_code_hashes if x != h]
    user.save(update_fields=["recovery_code_hashes"])
    return True


def verify_second_factor(user, code):
    """Code à 6 chiffres de l'application ou code de secours. Renvoie 'totp', 'recovery' ou None."""
    if check_totp(user, code):
        return "totp"
    if use_recovery_code(user, code):
        return "recovery"
    return None


def make_mfa_token(user):
    return signing.dumps({"uid": user.pk, "tv": user.token_version}, salt=_SALT)


def read_mfa_token(token):
    """Renvoie l'id utilisateur, ou None si le jeton est invalide ou expiré."""
    try:
        data = signing.loads(str(token or ""), salt=_SALT, max_age=MFA_TOKEN_SECONDS)
        return data["uid"], data["tv"]
    except (signing.BadSignature, KeyError, TypeError):
        return None


def two_factor_enforced(user):
    """La plateforme ou la compagnie impose-t-elle la double authentification à ce compte ?"""
    if user.is_platform_admin:
        return bool(getattr(settings, "REQUIRE_2FA_PLATFORM_ADMINS", False))
    m = user.membership
    return bool(m and m.role in ENFORCEABLE_ROLES and m.tenant.settings.get("require_2fa"))


def two_factor_required(user):
    """Imposée mais pas encore activée : le compte ne peut rien faire d'autre que l'activer."""
    return not user.totp_enabled and two_factor_enforced(user)
