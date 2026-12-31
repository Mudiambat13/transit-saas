import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Badge, Box, Divider, IconButton, Popover, Stack, Typography } from "@mui/material";
import NotificationsIcon from "@mui/icons-material/Notifications";
import ErrorIcon from "@mui/icons-material/Error";
import WarningIcon from "@mui/icons-material/Warning";
import InfoIcon from "@mui/icons-material/Info";
import { get } from "../services/api";
import type { OpsAlert } from "../types";

const POLL_MS = 60_000;
const ICON = { critical: <ErrorIcon color="error" fontSize="small" />, warning: <WarningIcon color="warning" fontSize="small" />, info: <InfoIcon color="info" fontSize="small" /> };
const TITLE: Record<OpsAlert["kind"], string> = {
  late_departure: "Départ en retard", departed_late: "Parti en retard", late_arrival: "Arrivée dépassée", gps_silence: "Signal GPS perdu", no_tracking: "Pas de suivi GPS",
};

/** Cloche d'alertes d'exploitation : interroge le serveur chaque minute (aucune notification poussée hors de l'application). */
export default function AlertsBell({ dark }: { dark?: boolean }) {
  const [alerts, setAlerts] = useState<OpsAlert[]>([]);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const nav = useNavigate();

  const load = useCallback(() => {
    get<{ alerts: OpsAlert[] }>("/alerts/").then((d) => setAlerts(d.alerts)).catch(() => { /* hors ligne : on garde l'état précédent */ });
  }, []);
  useEffect(() => {
    load();
    const id = setInterval(load, POLL_MS);
    const onVisible = () => { if (document.visibilityState === "visible") load(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", onVisible); };
  }, [load]);

  const actionable = alerts.filter((a) => a.severity !== "info");
  const worst = actionable.some((a) => a.severity === "critical") ? "error" : "warning";
  return (
    <>
      <IconButton aria-label={`Alertes d'exploitation (${actionable.length})`} onClick={(e) => { setAnchor(e.currentTarget); load(); }} sx={{ color: dark ? "white" : "text.secondary", bgcolor: dark ? "transparent" : "background.paper", boxShadow: dark ? 0 : 1 }}>
        <Badge badgeContent={actionable.length} color={worst} max={99}><NotificationsIcon /></Badge>
      </IconButton>
      <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: "bottom", horizontal: "right" }} transformOrigin={{ vertical: "top", horizontal: "right" }}>
        <Box sx={{ width: { xs: 300, sm: 380 }, maxHeight: 440, overflowY: "auto" }}>
          <Typography fontWeight={700} sx={{ p: 2, pb: 1 }}>Alertes d'exploitation</Typography>
          {alerts.length === 0 && <Typography color="text.secondary" sx={{ p: 2, pt: 0 }}>Rien à signaler : aucun retard ni perte de signal.</Typography>}
          {alerts.map((a, i) => (
            <Box key={`${a.trip_id}-${a.kind}`}>
              {i > 0 && <Divider />}
              <Stack direction="row" spacing={1.5} sx={{ p: 1.5, px: 2, cursor: "pointer", "&:hover": { bgcolor: "action.hover" } }}
                onClick={() => { setAnchor(null); nav(a.kind === "gps_silence" || a.kind === "no_tracking" ? "/tracking/live" : `/trips/${a.trip_id}`); }}>
                <Box sx={{ pt: 0.25 }}>{ICON[a.severity]}</Box>
                <Box sx={{ minWidth: 0 }}>
                  <Typography variant="body2" fontWeight={700}>{TITLE[a.kind]} · {a.reference}</Typography>
                  <Typography variant="body2">{a.message}</Typography>
                  <Typography variant="caption" color="text.secondary">{a.route} · bus {a.bus}</Typography>
                </Box>
              </Stack>
            </Box>
          ))}
        </Box>
      </Popover>
    </>
  );
}
