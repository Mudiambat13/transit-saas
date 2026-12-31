"""Jetons JWT liés à une version : changer le mot de passe ou désactiver un compte ferme toutes ses sessions."""
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import RefreshToken

from .twofactor import TWO_FACTOR_PATH_PREFIX, two_factor_required

# Seules routes utilisables tant que le mot de passe provisoire n'a pas été remplacé.
ALLOWED_WHEN_PASSWORD_CHANGE_REQUIRED = ("/api/v1/auth/change-password/", "/api/v1/auth/me/", "/api/v1/auth/logout/", "/api/v1/auth/refresh/")


def issue_tokens(user):
    refresh = RefreshToken.for_user(user)
    refresh["tv"] = user.token_version
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def revoke_sessions(user):
    """Invalide tous les jetons déjà émis pour cet utilisateur."""
    user.token_version += 1
    user.save(update_fields=["token_version"])


class VersionedJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        if token.get("tv", 0) != user.token_version:
            raise AuthenticationFailed("Session expirée, reconnectez-vous.", code="token_revoked")
        if user.must_change_password and request.path not in ALLOWED_WHEN_PASSWORD_CHANGE_REQUIRED:
            raise PermissionDenied({"detail": "Vous devez d'abord choisir votre propre mot de passe.", "code": "password_change_required"})
        if request.path not in ALLOWED_WHEN_PASSWORD_CHANGE_REQUIRED and not request.path.startswith(TWO_FACTOR_PATH_PREFIX) and two_factor_required(user):
            raise PermissionDenied({"detail": "Votre compagnie impose la double authentification : activez-la d'abord.", "code": "two_factor_required"})
        return user, token
