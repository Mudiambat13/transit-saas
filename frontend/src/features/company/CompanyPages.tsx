import { useEffect, useState } from "react";
import { Alert, Box, Button, Card, CardContent, Grid, LinearProgress, Paper, Stack, Switch, FormControlLabel, Table, TableBody, TableCell, TableHead, TableRow, Tab, Tabs, TextField, Typography } from "@mui/material";
import { Link } from "react-router-dom";
import { get, patch, post } from "../../services/api";
import { useAuth } from "../../services/auth";
import { CrudPage } from "../../components/CrudPage";
import { EmptyState, ErrorBox, fmtDateTime, fmtMoney, Loading, PageHeader, StatusChip, useLoad, useToast } from "../../components/common";
import type { Agency, Bus, Driver } from "../../types";

export function DashboardPage() {
  const { me } = useAuth();
  const { data, error, loading, reload } = useLoad(() => get("/reports/dashboard/"));
  if (error) return <ErrorBox message={error} onRetry={reload} />;
  if (loading || !data) return <Loading />;
  const stats: [string, string | number][] = [
    ["Voyages ouverts", data.trips.open], ["En embarquement", data.trips.boarding], ["Billets aujourd'hui", data.tickets_today],
    ["Billets ce mois", data.tickets_month], ["Annulations (mois)", data.cancelled_month],
  ];
  return (
    <>
      <PageHeader title={`Bonjour${me?.full_name ? `, ${me.full_name}` : ""}`} subtitle={me?.tenant?.name} />
      <Grid container spacing={2} sx={{ mb: 3 }}>
        {stats.map(([l, v]) => (
          <Grid item xs={6} md={2.4} key={l}><Card><CardContent><Typography variant="body2" color="text.secondary">{l}</Typography><Typography variant="h4" fontWeight={800}>{v}</Typography></CardContent></Card></Grid>
        ))}
      </Grid>
      {data.revenue_month.length > 0 && (
        <Alert severity="info" sx={{ mb: 3 }}>Ventes du mois : {data.revenue_month.map((r: any) => fmtMoney(r.total, r.currency)).join(" · ")}</Alert>
      )}
      <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }}>Prochains départs</Typography>
      <Paper>
        {!data.upcoming.length ? <EmptyState text="Aucun voyage à venir." /> : (
          <Table size="small">
            <TableHead><TableRow><TableCell>Voyage</TableCell><TableCell>Itinéraire</TableCell><TableCell>Départ</TableCell><TableCell>Remplissage</TableCell><TableCell>Statut</TableCell></TableRow></TableHead>
            <TableBody>
              {data.upcoming.map((t: any) => (
                <TableRow key={t.id} hover>
                  <TableCell><Link to={`/trips/${t.id}`}>{t.reference}</Link></TableCell><TableCell>{t.route}</TableCell>
                  <TableCell>{fmtDateTime(t.departure_at, me?.tenant?.timezone)}</TableCell>
                  <TableCell sx={{ minWidth: 150 }}><Box sx={{ display: "flex", alignItems: "center", gap: 1 }}><LinearProgress variant="determinate" value={Math.min(100, (100 * t.sold) / t.capacity)} sx={{ flex: 1, height: 8, borderRadius: 4 }} /><Typography variant="caption">{t.sold}/{t.capacity}</Typography></Box></TableCell>
                  <TableCell><StatusChip status={t.status} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Paper>
    </>
  );
}

export function AgenciesPage() {
  const { can } = useAuth();
  return (
    <CrudPage<Agency> title="Agences" endpoint="/agencies/" canEdit={can("agency.manage")} newLabel="Nouvelle agence"
      columns={[{ header: "Nom", render: (a) => <b>{a.name}</b> }, { header: "Ville", render: (a) => a.city }, { header: "Téléphone", render: (a) => a.phone || "—" }, { header: "Statut", render: (a) => (a.is_active ? "Active" : "Inactive") }]}
      fields={[{ name: "name", label: "Nom de l'agence", required: true }, { name: "city", label: "Ville", required: true }, { name: "address", label: "Adresse" }, { name: "phone", label: "Téléphone" }, { name: "is_active", label: "Agence active", type: "switch" }]} />
  );
}

export function FleetPage() {
  const { can } = useAuth();
  const [tab, setTab] = useState(0);
  const edit = can("fleet.manage");
  const accounts = useLoad(() => (can("user.manage") ? get<any>("/users/") : Promise.resolve(null)), []);
  return (
    <>
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}><Tab label="Bus" /><Tab label="Chauffeurs" /></Tabs>
      {tab === 0 ? (
        <CrudPage<Bus> key="bus" title="Bus" subtitle="Les sièges sont générés automatiquement selon la capacité" endpoint="/buses/" canEdit={edit} newLabel="Nouveau bus"
          columns={[{ header: "Immatriculation", render: (b) => <b>{b.plate}</b> }, { header: "Marque / modèle", render: (b) => `${b.brand} ${b.model}`.trim() || "—" }, { header: "Capacité", render: (b) => b.capacity }, { header: "État", render: (b) => b.status }]}
          fields={[{ name: "plate", label: "Immatriculation", required: true }, { name: "brand", label: "Marque" }, { name: "model", label: "Modèle" }, { name: "capacity", label: "Capacité (places)", type: "number", required: true },
            { name: "status", label: "État", type: "select", options: [{ value: "ACTIVE", label: "En service" }, { value: "MAINTENANCE", label: "En maintenance" }, { value: "RETIRED", label: "Retiré" }] }]}
          toPayload={(f, isNew) => ({ ...f, capacity: Number(f.capacity), ...(isNew ? { status: f.status || "ACTIVE" } : {}) })} />
      ) : (
        <CrudPage<Driver> key="drv" title="Chauffeurs" endpoint="/drivers/" canEdit={edit} newLabel="Nouveau chauffeur"
          columns={[{ header: "Nom", render: (d) => <b>{d.full_name}</b> }, { header: "Téléphone", render: (d) => d.phone || "—" }, { header: "Permis", render: (d) => d.license_number || "—" }, { header: "Compte (suivi GPS)", render: (d: any) => d.user_email || "—" }]}
          fields={[{ name: "full_name", label: "Nom complet", required: true }, { name: "phone", label: "Téléphone" }, { name: "license_number", label: "N° de permis" },
            ...(can("user.manage") ? [{ name: "user", label: "Compte utilisateur lié", type: "select" as const, helper: "Nécessaire pour que ce chauffeur suive ses voyages depuis son téléphone",
              options: [{ value: "", label: "Aucun" }, ...((accounts.data?.results ?? []).map((u: any) => ({ value: u.id, label: `${u.full_name || u.email} (${u.email})` })))] }] : []),
            { name: "is_active", label: "Actif", type: "switch" }]}
          toPayload={(f) => { const p: any = { ...f }; if ("user" in p) p.user = p.user === "" || p.user == null ? null : p.user; delete p.user_email; return p; }} />
      )}
    </>
  );
}

const ROLES = [
  { value: "COMPANY_ADMIN", label: "Administrateur de compagnie" }, { value: "AGENCY_MANAGER", label: "Responsable d'agence" },
  { value: "TICKET_AGENT", label: "Agent de billetterie" }, { value: "BOARDING_AGENT", label: "Agent d'embarquement" }, { value: "DRIVER", label: "Chauffeur / contrôleur" },
];

export function UsersPage() {
  const { can, me } = useAuth();
  const isAdmin = can("user.manage");
  const agencies = useLoad(() => get<any>("/agencies/"));
  const agencyList: Agency[] = agencies.data?.results ?? [];
  // Le responsable d'agence ne gère que son équipe (le serveur l'impose aussi) : rôles limités, agence imposée.
  const roles = isAdmin ? ROLES : ROLES.filter((r) => ["TICKET_AGENT", "BOARDING_AGENT", "DRIVER"].includes(r.value));
  return (
    <CrudPage<any> title={isAdmin ? "Utilisateurs" : "Mon équipe"}
      subtitle={isAdmin ? "L'administrateur gère tous les comptes ; les permissions sont appliquées côté serveur selon le rôle" : "Vous gérez les agents de billetterie, d'embarquement et les chauffeurs de votre agence"}
      endpoint="/users/" canEdit newLabel={isAdmin ? "Nouvel utilisateur" : "Nouveau membre"}
      columns={[{ header: "Nom", render: (u) => <b>{u.full_name || "—"}</b> }, { header: "E-mail", render: (u) => u.email },
        { header: "Rôle", render: (u) => ROLES.find((r) => r.value === u.role)?.label ?? "—" },
        { header: "Agence", render: (u) => agencyList.find((a) => a.id === u.agency)?.name ?? (u.agency ? `#${u.agency}` : "Toute la compagnie") },
        { header: "Statut", render: (u) => (u.is_active ? "Actif" : "Désactivé") },
        { header: "2FA", render: (u) => (u.two_factor_enabled ? (
            <Stack direction="row" spacing={1} alignItems="center">
              <span>Activée</span>
              {isAdmin && u.id !== me?.id && <Button size="small" color="warning" onClick={async () => {
                if (!window.confirm(`Retirer la double authentification de ${u.full_name || u.email} ? Elle devra la réactiver, et ses sessions seront fermées.`)) return;
                try { await post(`/users/${u.id}/reset-2fa/`); window.location.reload(); } catch (e) { window.alert(e instanceof Error ? e.message : "Échec"); }
              }}>Réinitialiser</Button>}
            </Stack>) : "—") }]}
      fields={[{ name: "full_name", label: "Nom complet" }, { name: "email", label: "E-mail", type: "email", required: true }, { name: "phone", label: "Téléphone" },
        { name: "role", label: "Rôle", type: "select", options: roles, required: true },
        ...(isAdmin ? [{ name: "agency", label: "Agence (périmètre)", type: "select" as const, helper: "Obligatoire pour un responsable d'agence et un agent de billetterie",
          options: [{ value: "", label: "Toute la compagnie" }, ...agencyList.map((a) => ({ value: a.id, label: a.name }))] }] : []),
        { name: "password", label: "Mot de passe", type: "password", helper: "Mot de passe provisoire à communiquer ; la personne peut ensuite le changer. Laisser vide pour ne pas le modifier" },
        { name: "is_active", label: "Compte actif", type: "switch" }]}
      toPayload={(f, isNew) => {
        const p: any = { ...f };
        if (isAdmin) p.agency = f.agency === "" || f.agency == null ? null : f.agency; else delete p.agency;
        if (!p.password) delete p.password;
        if (!isNew) delete p.email;
        return p;
      }} />
  );
}

export function SettingsPage() {
  const { me } = useAuth();
  const { data, error, loading, reload } = useLoad(() => get<any>("/company/profile/"));
  const [form, setForm] = useState<any>(null);
  const { toast, node } = useToast();
  useEffect(() => { if (data) setForm(data); }, [data]);
  if (error) return <ErrorBox message={error} onRetry={reload} />;
  if (loading || !form) return <Loading />;
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  const setOpt = (k: string, v: boolean) => setForm({ ...form, settings: { ...(form.settings ?? {}), [k]: v } });
  const setVal = (k: string, v: string) => setForm({ ...form, settings: { ...(form.settings ?? {}), [k]: v } });
  const num = (k: string) => form.settings?.[k] ?? "";
  const save = async () => {
    try {
      const { name, currency, timezone, contact_email, contact_phone, address, settings } = form;
      await patch("/company/profile/", { name, currency, timezone, contact_email, contact_phone, address, settings });
      toast.ok("Paramètres enregistrés. Reconnectez-vous pour les appliquer partout.");
    } catch (e) { toast.fail(e); }
  };
  return (
    <>
      <PageHeader title="Profil de la compagnie" subtitle={me?.tenant?.slug} />
      <Paper sx={{ p: 3, maxWidth: 640 }}>
        <Stack spacing={2}>
          <TextField label="Nom commercial" value={form.name} onChange={(e) => set("name", e.target.value)} size="small" />
          <Stack direction="row" spacing={2}>
            <TextField label="Devise" value={form.currency} onChange={(e) => set("currency", e.target.value.toUpperCase())} size="small" sx={{ flex: 1 }} inputProps={{ maxLength: 3 }} />
            <TextField label="Fuseau horaire" value={form.timezone} onChange={(e) => set("timezone", e.target.value)} size="small" sx={{ flex: 2 }} />
          </Stack>
          <TextField label="E-mail de contact" value={form.contact_email} onChange={(e) => set("contact_email", e.target.value)} size="small" />
          <TextField label="Téléphone" value={form.contact_phone} onChange={(e) => set("contact_phone", e.target.value)} size="small" />
          <TextField label="Adresse" value={form.address} onChange={(e) => set("address", e.target.value)} size="small" />
          <FormControlLabel label="Gestion des sièges (attribution à la vente)" control={<Switch checked={form.settings?.seat_selection !== false} onChange={(e) => setOpt("seat_selection", e.target.checked)} />} />
          <FormControlLabel label="Téléphone du passager obligatoire" control={<Switch checked={!!form.settings?.passenger_phone_required} onChange={(e) => setOpt("passenger_phone_required", e.target.checked)} />} />
          <Typography fontWeight={700} sx={{ pt: 1 }}>Billet imprimé</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: -1 }}>Ces informations figurent sur le billet au format ticket de caisse. Laissez vide ce qui ne s'applique pas : une ligne vide n'est pas imprimée.</Typography>
          <TextField label="Mentions légales (RCCM, ID NAT, agrément…)" value={form.settings?.legal_mentions ?? ""} onChange={(e) => setVal("legal_mentions", e.target.value)} size="small" multiline minRows={2} inputProps={{ maxLength: 400 }} />
          <Stack direction="row" spacing={2}>
            <TextField label="Embarquement avant le départ (min)" type="number" value={num("boarding_lead_minutes")} onChange={(e) => setVal("boarding_lead_minutes", e.target.value)} size="small" sx={{ flex: 1 }} helperText="30 par défaut" inputProps={{ min: 0, max: 600 }} />
            <TextField label="Arrivée conseillée avant (min)" type="number" value={num("arrival_advice_minutes")} onChange={(e) => setVal("arrival_advice_minutes", e.target.value)} size="small" sx={{ flex: 1 }} inputProps={{ min: 0, max: 600 }} />
          </Stack>
          <Stack direction="row" spacing={2}>
            <TextField label="Validité du billet (jours)" type="number" value={num("ticket_validity_days")} onChange={(e) => setVal("ticket_validity_days", e.target.value)} size="small" sx={{ flex: 1 }} helperText="Information imprimée, non contrôlée par le système" inputProps={{ min: 0, max: 3650 }} />
            <TextField label="Franchise de bagage (kg)" type="number" value={num("baggage_allowance_kg")} onChange={(e) => setVal("baggage_allowance_kg", e.target.value)} size="small" sx={{ flex: 1 }} inputProps={{ min: 0, max: 500 }} />
          </Stack>
          <Typography fontWeight={700} sx={{ pt: 1 }}>Sécurité et alertes</Typography>
          <FormControlLabel control={<Switch checked={!!form.settings?.require_2fa} onChange={(e) => setOpt("require_2fa", e.target.checked)} />}
            label="Imposer la double authentification aux administrateurs et responsables d'agence" />
          <Stack direction="row" spacing={2}>
            <TextField label="Retard signalé après (min)" type="number" value={num("late_departure_grace_minutes")} onChange={(e) => setVal("late_departure_grace_minutes", e.target.value)} size="small" sx={{ flex: 1 }} helperText="15 par défaut" inputProps={{ min: 0, max: 240 }} />
            <TextField label="Signal GPS perdu après (min)" type="number" value={num("gps_silence_minutes")} onChange={(e) => setVal("gps_silence_minutes", e.target.value)} size="small" sx={{ flex: 1 }} helperText="10 par défaut" inputProps={{ min: 0, max: 240 }} />
          </Stack>
          <TextField label="Message libre en bas du billet" value={form.settings?.ticket_notice ?? ""} onChange={(e) => setVal("ticket_notice", e.target.value)} size="small" inputProps={{ maxLength: 300 }} />
          <Box><Button variant="contained" onClick={save}>Enregistrer</Button></Box>
        </Stack>
      </Paper>
      {node}
    </>
  );
}

export function AuditPage() {
  const { data, error, loading, reload } = useLoad(() => get<any[]>("/company/audit/"));
  return (
    <>
      <PageHeader title="Journal d'audit" subtitle="Annulations, validations, clôtures, réouvertures et connexions" />
      <Paper>
        {error ? <ErrorBox message={error} onRetry={reload} /> : loading ? <Loading /> : !data?.length ? <EmptyState text="Aucun événement." /> : (
          <Table size="small">
            <TableHead><TableRow><TableCell>Date</TableCell><TableCell>Action</TableCell><TableCell>Acteur</TableCell><TableCell>Détail</TableCell></TableRow></TableHead>
            <TableBody>{data.map((r) => <TableRow key={r.id}><TableCell>{fmtDateTime(r.created_at)}</TableCell><TableCell>{r.action}</TableCell><TableCell>{r.actor ?? "—"}</TableCell><TableCell sx={{ color: "text.secondary" }}>{Object.entries(r.metadata ?? {}).map(([k, v]) => `${k}: ${v}`).join(" · ")}</TableCell></TableRow>)}</TableBody>
          </Table>
        )}
      </Paper>
    </>
  );
}
