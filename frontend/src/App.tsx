import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import AppLayout from "./layouts/AppLayout";
import { Loading } from "./components/common";
import { useAuth } from "./services/auth";
import LoginPage from "./features/auth/LoginPage";
import { CompaniesPage, PlansPage, PlatformAuditPage, PlatformDashboard } from "./features/platform/PlatformPages";
import { AgenciesPage, AuditPage, DashboardPage, FleetPage, SettingsPage, UsersPage } from "./features/company/CompanyPages";
import LandingPage from "./features/landing/LandingPage";
import { PasswordPage } from "./features/account/PasswordPage";
import { SecurityPage } from "./features/account/SecurityPage";
import TripsPage from "./features/trips/TripsPage";
import TripDetailPage from "./features/trips/TripDetailPage";
import { SellTicketPage, TicketsPage } from "./features/ticketing/TicketPages";
import ScannerPage from "./features/boarding/ScannerPage";
import DriverTrackingPage from "./features/tracking/DriverTrackingPage";
import LiveMapPage from "./features/tracking/LiveMapPage";
import PublicTrackPage from "./features/tracking/PublicTrackPage";
import { Alert } from "@mui/material";

/** Garde de route : l'UI se limite à masquer ; chaque endpoint reste protégé côté serveur. */
function Guard({ platform, perm }: { platform?: boolean; perm?: string }) {
  const { me, loading, can } = useAuth();
  const loc = useLocation();
  if (loading) return <Loading />;
  if (!me) return <Navigate to={loc.pathname === "/" ? "/accueil" : "/login"} replace />;  // la porte d'entrée est la page d'accueil
  // Mot de passe provisoire : rien d'autre n'est accessible (le serveur l'impose aussi).
  if (me.must_change_password && loc.pathname !== "/account/password") return <Navigate to="/account/password" replace />;
  // Double authentification imposée par la compagnie : seule la page d'activation est accessible (le serveur l'impose aussi).
  const securityPath = me.is_platform_admin ? "/platform/security" : "/account/security";
  if (me.two_factor_required && loc.pathname !== securityPath) return <Navigate to={securityPath} replace />;
  if (platform && !me.is_platform_admin) return <Navigate to="/" replace />;
  if (!platform && me.is_platform_admin) return <Navigate to="/platform" replace />;
  if (perm && !can(perm)) return <Alert severity="warning">Vous n'avez pas accès à cette page.</Alert>;
  return <Outlet />;
}

function Home() {
  const { me, can } = useAuth();
  if (me?.role === "DRIVER" && can("tracking.manage")) return <Navigate to="/tracking" replace />;
  if (can("report.view")) return <DashboardPage />;
  if (can("ticket.create")) return <Navigate to="/tickets/new" replace />;
  if (can("boarding.scan")) return <Navigate to="/boarding" replace />;
  return <Navigate to="/trips" replace key={me?.id} />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/accueil" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/suivi/:code" element={<PublicTrackPage />} />
      <Route element={<AppLayout />}>
        <Route element={<Guard platform />}>
          <Route path="/platform" element={<PlatformDashboard />} />
          <Route path="/platform/companies" element={<CompaniesPage />} />
          <Route path="/platform/plans" element={<PlansPage />} />
          <Route path="/platform/audit" element={<PlatformAuditPage />} />
          <Route path="/platform/security" element={<SecurityPage />} />
        </Route>
        <Route element={<Guard />}>
          <Route path="/" element={<Home />} />
          <Route path="/trips" element={<TripsPage />} />
          <Route path="/trips/:id" element={<TripDetailPage />} />
          <Route path="/tickets" element={<TicketsPage />} />
          <Route path="/tickets/new" element={<SellTicketPage />} />
          <Route path="/boarding" element={<ScannerPage />} />
          <Route path="/tracking" element={<DriverTrackingPage />} />
          <Route path="/tracking/live" element={<LiveMapPage />} />
          <Route path="/fleet" element={<FleetPage />} />
          <Route path="/agencies" element={<AgenciesPage />} />
          <Route path="/users" element={<UsersPage />} />
          <Route path="/account/password" element={<PasswordPage />} />
          <Route path="/account/security" element={<SecurityPage />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
