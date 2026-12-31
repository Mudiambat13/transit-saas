from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

import base64

from django.conf import settings
from django.core.cache import cache

from apps.audit import service as audit
from apps.audit.models import AuditLog

from .authentication import issue_tokens, revoke_sessions
from .models import Membership, Role, User
from .permissions import HasTenantPermission, permissions_for
from .serializers import (
    TEAM_ROLES, ChangePasswordSerializer, CompanyProfileSerializer, LoginSerializer, UserSerializer, ensure_another_admin, me_payload,
)
from apps.ticketing.qr import qr_png_bytes

from .tenancy import TenantModelViewSet, get_tenant
from .twofactor import (
    check_totp, encrypt_secret, generate_recovery_codes, make_mfa_token, new_secret, provisioning_uri, read_mfa_token,
    two_factor_enforced, two_factor_required, verify_second_factor,
)


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        # Verrouillage par compte : au-delà de N échecs, on bloque quelques minutes même si l'attaquant change d'adresse IP.
        key = "login-fail:" + str(request.data.get("email", "")).strip().lower()[:254]
        if cache.get(key, 0) >= settings.LOGIN_MAX_FAILURES:
            audit.log("auth.login_locked", email_hint=str(request.data.get("email", ""))[:3] + "***")
            return Response({"detail": "Trop de tentatives. Réessayez dans quelques minutes.", "code": "locked"}, status=429)
        ser = LoginSerializer(data=request.data)
        if not ser.is_valid():
            cache.set(key, cache.get(key, 0) + 1, settings.LOGIN_LOCKOUT_SECONDS)
            audit.log("auth.login_failed", email_hint=str(request.data.get("email", ""))[:3] + "***")
            return Response({"detail": "Email ou mot de passe incorrect.", "code": "invalid_credentials"}, status=401)
        cache.delete(key)
        user = ser.validated_data["user"]
        m = user.membership
        if not user.is_platform_admin and (m is None or not m.tenant.is_active):
            audit.log("auth.login_blocked", actor=user, tenant=m.tenant if m else None)
            return Response({"detail": "Compte sans compagnie active ou compagnie suspendue.", "code": "tenant_inactive"}, status=403)
        if user.totp_enabled:
            # Mot de passe correct, mais la session n'est ouverte qu'avec le second facteur.
            audit.log("auth.login_mfa_pending", actor=user, tenant=m.tenant if m else None)
            return Response({"mfa_required": True, "mfa_token": make_mfa_token(user)})
        audit.log("auth.login", actor=user, tenant=m.tenant if m else None)
        return Response({**issue_tokens(user), "user": me_payload(user)})


class LoginMfaView(APIView):
    """Seconde étape de connexion : code de l'application d'authentification ou code de secours."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        ident = read_mfa_token(request.data.get("mfa_token"))
        user = User.objects.filter(pk=ident[0], is_active=True).first() if ident else None
        if not user or user.token_version != ident[1] or not user.totp_enabled:
            return Response({"detail": "Connexion expirée, recommencez.", "code": "mfa_expired"}, status=401)
        key = f"mfa-fail:{user.pk}"
        if cache.get(key, 0) >= settings.LOGIN_MAX_FAILURES:
            return Response({"detail": "Trop de tentatives. Réessayez dans quelques minutes.", "code": "locked"}, status=429)
        m = user.membership
        tenant = m.tenant if m else None
        method = verify_second_factor(user, request.data.get("code"))
        if not method:
            cache.set(key, cache.get(key, 0) + 1, settings.LOGIN_LOCKOUT_SECONDS)
            audit.log("auth.mfa_failed", actor=user, tenant=tenant)
            return Response({"detail": "Code incorrect.", "code": "invalid_code"}, status=401)
        cache.delete(key)
        audit.log("auth.login", actor=user, tenant=tenant, method=method)
        if method == "recovery":
            audit.log("auth.recovery_code_used", actor=user, tenant=tenant, remaining=len(user.recovery_code_hashes))
        return Response({**issue_tokens(user), "user": me_payload(user), "recovery_codes_left": len(user.recovery_code_hashes)})


def _qr_data_url(text):
    return "data:image/png;base64," + base64.b64encode(qr_png_bytes(text)).decode()


class TwoFactorView(APIView):
    """État de la double authentification du compte connecté."""

    def get(self, request):
        u = request.user
        return Response({"enabled": u.totp_enabled, "required": two_factor_required(u), "recovery_codes_left": len(u.recovery_code_hashes) if u.totp_enabled else 0})


class TwoFactorSetupView(APIView):
    """Démarre l'activation : génère un secret (pas encore actif) et le QR code à scanner."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        u = request.user
        if u.totp_enabled:
            raise ValidationError("La double authentification est déjà activée.")
        secret = new_secret()
        u.totp_secret = encrypt_secret(secret)
        u.save(update_fields=["totp_secret"])
        uri = provisioning_uri(u, secret)
        return Response({"secret": secret, "otpauth_uri": uri, "qr": _qr_data_url(uri)})


class TwoFactorEnableView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        u = request.user
        if u.totp_enabled:
            raise ValidationError("La double authentification est déjà activée.")
        if not u.totp_secret:
            raise ValidationError("Démarrez d'abord l'activation.")
        if not check_totp(u, request.data.get("code")):
            raise ValidationError({"code": "Code incorrect. Vérifiez l'heure de votre téléphone."})
        u.totp_enabled = True
        u.save(update_fields=["totp_enabled"])
        codes = generate_recovery_codes(u)
        revoke_sessions(u)  # les autres appareils déjà connectés devront refaire la connexion complète
        m = u.membership
        audit.log("auth.2fa_enabled", actor=u, tenant=m.tenant if m else None)
        return Response({"ok": True, "recovery_codes": codes, **issue_tokens(u)})


def _confirm_password_and_code(request):
    u = request.user
    if not u.check_password(str(request.data.get("password", ""))):
        raise ValidationError({"password": "Mot de passe incorrect."})
    if not verify_second_factor(u, request.data.get("code")):
        raise ValidationError({"code": "Code incorrect."})
    return u


class TwoFactorDisableView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        u = request.user
        if not u.totp_enabled:
            raise ValidationError("La double authentification n'est pas activée.")
        if two_factor_enforced(u):
            raise ValidationError("Votre compagnie impose la double authentification : elle ne peut pas être désactivée.")
        _confirm_password_and_code(request)
        u.totp_enabled = False
        u.totp_secret = ""
        u.totp_last_step = 0
        u.recovery_code_hashes = []
        u.save(update_fields=["totp_enabled", "totp_secret", "totp_last_step", "recovery_code_hashes"])
        revoke_sessions(u)
        m = u.membership
        audit.log("auth.2fa_disabled", actor=u, tenant=m.tenant if m else None)
        return Response({"ok": True, **issue_tokens(u)})


class TwoFactorRecoveryCodesView(APIView):
    """Régénère les codes de secours (les anciens cessent de fonctionner)."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        u = request.user
        if not u.totp_enabled:
            raise ValidationError("La double authentification n'est pas activée.")
        _confirm_password_and_code(request)
        m = u.membership
        audit.log("auth.recovery_codes_regenerated", actor=u, tenant=m.tenant if m else None)
        return Response({"recovery_codes": generate_recovery_codes(u)})


class RefreshView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        try:
            old = RefreshToken(str(request.data.get("refresh", "")))
            user = User.objects.get(pk=old["user_id"], is_active=True)
        except (TokenError, User.DoesNotExist, KeyError):
            return Response({"detail": "Session expirée.", "code": "token_invalid"}, status=401)
        if old.get("tv", 0) != user.token_version:  # session fermée (mot de passe changé, compte désactivé…)
            return Response({"detail": "Session expirée.", "code": "token_revoked"}, status=401)
        return Response(issue_tokens(user))


class LogoutView(APIView):
    def post(self, request):
        token = request.data.get("refresh")
        if token:
            try:
                # Sans app blacklist : on journalise la déconnexion ; le client supprime ses jetons.
                RefreshToken(token)
            except Exception:
                pass
        m = request.user.membership
        audit.log("auth.logout", actor=request.user, tenant=m.tenant if m else None)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(me_payload(request.user))


class CompanyProfileView(APIView):
    permission_classes = [HasTenantPermission]

    def get_permissions(self):
        self.required_perm = "company.manage" if self.request.method in ("PATCH", "PUT") else None
        return super().get_permissions()

    def get(self, request):
        return Response(CompanyProfileSerializer(get_tenant(request), context={"request": request}).data)

    def patch(self, request):
        tenant = get_tenant(request)
        ser = CompanyProfileSerializer(tenant, data=request.data, partial=True, context={"request": request})
        ser.is_valid(raise_exception=True)
        ser.save()
        audit.log("company.updated", actor=request.user, tenant=tenant, entity="Tenant", entity_id=tenant.id,
                  fields=list(request.data.keys()))
        return Response(ser.data)


class UserViewSet(TenantModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    # `user.manage_team` : administrateur (tout) et responsable d'agence (son équipe). Le périmètre est appliqué ci-dessous.
    required_perms = {"*": "user.manage_team"}
    search_fields = ["email", "full_name", "phone"]

    def get_queryset(self):
        m = self.request.user.membership
        qs = User.objects.filter(memberships__tenant=m.tenant)
        if "user.manage" not in permissions_for(m):
            if m.agency_id is None:
                return User.objects.none()
            qs = User.objects.filter(memberships__tenant=m.tenant, memberships__agency=m.agency, memberships__role__in=TEAM_ROLES)
        return qs.distinct().order_by("full_name")

    def perform_create(self, serializer):
        user = serializer.save()
        audit.log("user.created", actor=self.request.user, tenant=get_tenant(self.request), entity="User", entity_id=user.id)

    def perform_update(self, serializer):
        user = serializer.save()
        audit.log("user.updated", actor=self.request.user, tenant=get_tenant(self.request), entity="User", entity_id=user.id)

    @action(detail=True, methods=["post"], url_path="reset-2fa")
    def reset_two_factor(self, request, pk=None):
        """Téléphone perdu : l'administrateur retire la double authentification d'un collaborateur (il la réactivera lui-même)."""
        m = request.user.membership
        if "user.manage" not in permissions_for(m):
            raise PermissionDenied("Réservé à l'administrateur de la compagnie.")
        target = self.get_object()
        if target.pk == request.user.pk:
            raise ValidationError("Pour votre propre compte, utilisez la page Sécurité.")
        target.totp_enabled = False
        target.totp_secret = ""
        target.totp_last_step = 0
        target.recovery_code_hashes = []
        target.save(update_fields=["totp_enabled", "totp_secret", "totp_last_step", "recovery_code_hashes"])
        revoke_sessions(target)
        audit.log("user.2fa_reset", actor=request.user, tenant=get_tenant(request), entity="User", entity_id=target.id)
        return Response({"ok": True})

    def perform_destroy(self, instance):
        # Désactivation plutôt que suppression (traçabilité).
        if instance.pk == self.request.user.pk:
            raise ValidationError("Vous ne pouvez pas désactiver votre propre compte.")
        target = instance.memberships.filter(tenant=get_tenant(self.request)).first()
        if target and target.role == Role.COMPANY_ADMIN:
            ensure_another_admin(target.tenant, exclude_user=instance)
        instance.is_active = False
        instance.token_version += 1
        instance.save(update_fields=["is_active", "token_version"])
        Membership.objects.filter(user=instance, tenant=get_tenant(self.request)).update(is_active=False)
        audit.log("user.deactivated", actor=self.request.user, tenant=get_tenant(self.request), entity="User", entity_id=instance.id)


class ChangePasswordView(APIView):
    """Changement de son propre mot de passe (mot de passe actuel exigé)."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        ser = ChangePasswordSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        request.user.set_password(ser.validated_data["new_password"])
        request.user.must_change_password = False
        request.user.save(update_fields=["password", "must_change_password"])
        revoke_sessions(request.user)  # les autres appareils doivent se reconnecter ; celui-ci reçoit de nouveaux jetons
        m = request.user.membership
        audit.log("auth.password_changed", actor=request.user, tenant=m.tenant if m else None)
        return Response({"ok": True, **issue_tokens(request.user)})


class AuditLogListView(APIView):
    permission_classes = [HasTenantPermission]
    required_perm = "report.view"

    def get(self, request):
        tenant = get_tenant(request)
        qs = AuditLog.objects.filter(tenant=tenant)
        action = request.query_params.get("action")
        if action:
            qs = qs.filter(action__startswith=action)
        rows = qs.select_related("actor")[:200]
        return Response([{
            "id": r.id, "action": r.action, "entity": r.entity, "entity_id": r.entity_id,
            "actor": r.actor.email if r.actor else None, "metadata": r.metadata,
            "created_at": r.created_at,
        } for r in rows])
