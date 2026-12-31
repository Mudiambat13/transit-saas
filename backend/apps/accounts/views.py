from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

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
from .tenancy import TenantModelViewSet, get_tenant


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
        audit.log("auth.login", actor=user, tenant=m.tenant if m else None)
        return Response({**issue_tokens(user), "user": me_payload(user)})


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
