from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.accounts import views as accounts
from apps.agencies.api import AgencyViewSet
from apps.boarding import api as boarding
from apps.fleet.api import BusViewSet, DriverViewSet
from apps.manifests import api as manifests
from apps.reports import api as reports
from apps.tenants import api as platform
from apps.tracking import api as tracking
from apps.ticketing.api import TicketViewSet
from apps.trips.api import TripViewSet

router = DefaultRouter()
router.register("agencies", AgencyViewSet, basename="agency")
router.register("users", accounts.UserViewSet, basename="user")
router.register("buses", BusViewSet, basename="bus")
router.register("drivers", DriverViewSet, basename="driver")
router.register("trips", TripViewSet, basename="trip")
router.register("tickets", TicketViewSet, basename="ticket")

platform_router = DefaultRouter()
platform_router.register("tenants", platform.PlatformTenantViewSet, basename="platform-tenant")
platform_router.register("plans", platform.PlanViewSet, basename="platform-plan")

urlpatterns = [
    path("auth/login/", accounts.LoginView.as_view()),
    path("auth/login/mfa/", accounts.LoginMfaView.as_view()),
    path("auth/2fa/", accounts.TwoFactorView.as_view()),
    path("auth/2fa/setup/", accounts.TwoFactorSetupView.as_view()),
    path("auth/2fa/enable/", accounts.TwoFactorEnableView.as_view()),
    path("auth/2fa/disable/", accounts.TwoFactorDisableView.as_view()),
    path("auth/2fa/recovery-codes/", accounts.TwoFactorRecoveryCodesView.as_view()),
    path("auth/refresh/", accounts.RefreshView.as_view()),
    path("auth/logout/", accounts.LogoutView.as_view()),
    path("auth/me/", accounts.MeView.as_view()),
    path("auth/change-password/", accounts.ChangePasswordView.as_view()),
    path("company/profile/", accounts.CompanyProfileView.as_view()),
    path("company/audit/", accounts.AuditLogListView.as_view()),
    path("platform/metrics/", platform.PlatformMetricsView.as_view()),
    path("platform/audit/", platform.PlatformAuditView.as_view()),
    path("platform/", include(platform_router.urls)),
    path("boarding/scan/", boarding.ScanView.as_view()),
    path("trips/<int:trip_id>/boarding/", boarding.TripBoardingView.as_view()),
    path("trips/<int:trip_id>/boarding/events/", boarding.TripBoardingEventsView.as_view()),
    path("trips/<int:trip_id>/manifests/", manifests.TripManifestsView.as_view()),
    path("trips/<int:trip_id>/manifests/preview/", manifests.PreviewManifestView.as_view()),
    path("trips/<int:trip_id>/manifests/finalize/", manifests.FinalizeManifestView.as_view()),
    path("trips/<int:trip_id>/stats/", reports.TripStatsView.as_view()),
    path("trips/<int:trip_id>/tracking/", tracking.TripTrackingView.as_view()),
    path("trips/<int:trip_id>/tracking/start/", tracking.StartTrackingView.as_view()),
    path("trips/<int:trip_id>/tracking/stop/", tracking.StopTrackingView.as_view()),
    path("tracking/ingest/", tracking.IngestView.as_view()),
    path("tracking/end/", tracking.EndView.as_view()),
    path("alerts/", tracking.AlertsView.as_view()),
    path("tracking/live/", tracking.LiveFleetView.as_view()),
    path("tracking/my-trips/", tracking.MyTripsView.as_view()),
    path("public/track/<str:code>/", tracking.PublicTrackView.as_view()),
    path("manifests/<int:pk>/", manifests.ManifestDetailView.as_view()),
    path("manifests/<int:pk>/pdf/", manifests.ManifestPdfView.as_view()),
    path("reports/dashboard/", reports.DashboardView.as_view()),
    path("", include(router.urls)),
]
