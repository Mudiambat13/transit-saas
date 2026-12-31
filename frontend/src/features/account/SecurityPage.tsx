import { useState } from "react";
import { Alert, Box, Button, Chip, Paper, Stack, TextField, Typography } from "@mui/material";
import { get, post } from "../../services/api";
import { useAuth } from "../../services/auth";
import { Loading, PageHeader, useLoad, useToast } from "../../components/common";

interface Status { enabled: boolean; required: boolean; recovery_codes_left: number }
interface Setup { secret: string; otpauth_uri: string; qr: string }
type Tokens = { access: string; refresh: string };

/** Double authentification : code à 6 chiffres d'une application (Google Authenticator, Microsoft Authenticator, Aegis…). */
export function SecurityPage() {
  const { me, applyTokens } = useAuth();
  const { data, loading, reload } = useLoad(() => get<Status>("/auth/2fa/"));
  const { toast, node } = useToast();
  const [setup, setSetup] = useState<Setup | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);  // affichés une seule fois
  const [mode, setMode] = useState<"disable" | "regen" | null>(null);
  const [busy, setBusy] = useState(false);

  if (loading || !data) return <Loading />;

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try { await fn(); } catch (e) { toast.fail(e); } finally { setBusy(false); }
  };
  const start = () => run(async () => { setSetup(await post<Setup>("/auth/2fa/setup/")); setCode(""); });
  const enable = () => run(async () => {
    const d = await post<Tokens & { recovery_codes: string[] }>("/auth/2fa/enable/", { code });
    await applyTokens(d);
    setSetup(null); setCode(""); setCodes(d.recovery_codes);
    await reload();
    toast.ok("Double authentification activée.");
  });
  const disable = () => run(async () => {
    const d = await post<Tokens>("/auth/2fa/disable/", { password, code });
    await applyTokens(d);
    setMode(null); setPassword(""); setCode("");
    await reload();
    toast.ok("Double authentification désactivée.");
  });
  const regen = () => run(async () => {
    const d = await post<{ recovery_codes: string[] }>("/auth/2fa/recovery-codes/", { password, code });
    setCodes(d.recovery_codes); setMode(null); setPassword(""); setCode("");
    await reload();
  });
  const download = () => {
    const blob = new Blob([`Codes de secours Transit SaaS (${me?.email})\nChaque code ne sert qu'une fois.\n\n${codes!.join("\n")}\n`], { type: "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "codes-de-secours.txt"; a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <>
      <PageHeader title="Sécurité du compte" subtitle="Protégez votre compte avec un code à usage unique en plus du mot de passe" />
      {me?.two_factor_required && !data.enabled && (
        <Alert severity="warning" sx={{ mb: 2 }}>Votre compagnie impose la double authentification : activez-la pour continuer à utiliser l'application.</Alert>
      )}
      <Paper sx={{ p: 3, maxWidth: 560 }}>
        <Stack spacing={2}>
          <Stack direction="row" spacing={1.5} alignItems="center">
            <Typography fontWeight={700}>Double authentification</Typography>
            <Chip size="small" color={data.enabled ? "success" : "default"} label={data.enabled ? "Activée" : "Désactivée"} />
          </Stack>

          {codes && (
            <Alert severity="info" action={<Button color="inherit" size="small" onClick={download}>Télécharger</Button>}>
              <Typography variant="body2" fontWeight={700}>Codes de secours — notez-les maintenant, ils ne seront plus affichés.</Typography>
              <Typography variant="body2" sx={{ mb: 1 }}>Chacun remplace un code de l'application, une seule fois (téléphone perdu ou cassé).</Typography>
              <Box sx={{ fontFamily: "monospace", columnCount: 2, fontSize: 15 }}>{codes.map((c) => <div key={c}>{c}</div>)}</Box>
              <Button size="small" sx={{ mt: 1 }} onClick={() => setCodes(null)}>J'ai conservé mes codes</Button>
            </Alert>
          )}

          {!data.enabled && !setup && (
            <>
              <Typography variant="body2" color="text.secondary">Après activation, chaque connexion demandera le code affiché par votre téléphone. Il vous faut une application d'authentification (Google Authenticator, Microsoft Authenticator, Aegis…).</Typography>
              <Box><Button variant="contained" onClick={start} disabled={busy}>Activer</Button></Box>
            </>
          )}

          {!data.enabled && setup && (
            <Stack spacing={2}>
              <Typography variant="body2">1. Dans l'application, ajoutez un compte en scannant ce QR code.</Typography>
              <Box component="img" src={setup.qr} alt="QR code d'activation" sx={{ width: 200, height: 200, alignSelf: "center", border: "1px solid", borderColor: "divider" }} />
              <Typography variant="body2" color="text.secondary">Pas de caméra ? Saisissez cette clé à la main : <b style={{ fontFamily: "monospace", letterSpacing: 1 }}>{setup.secret}</b></Typography>
              <Typography variant="body2">2. Saisissez le code à 6 chiffres affiché pour confirmer.</Typography>
              <TextField label="Code à 6 chiffres" size="small" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" inputProps={{ inputMode: "numeric", maxLength: 6 }} />
              <Stack direction="row" spacing={1}>
                <Button variant="contained" onClick={enable} disabled={busy || code.trim().length !== 6}>Confirmer l'activation</Button>
                <Button onClick={() => setSetup(null)}>Annuler</Button>
              </Stack>
            </Stack>
          )}

          {data.enabled && (
            <>
              <Typography variant="body2" color="text.secondary">Codes de secours restants : <b>{data.recovery_codes_left}</b>{data.recovery_codes_left <= 2 && " — pensez à en générer de nouveaux."}</Typography>
              {!mode && (
                <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                  <Button variant="outlined" onClick={() => setMode("regen")}>Nouveaux codes de secours</Button>
                  {!data.required && <Button color="error" onClick={() => setMode("disable")}>Désactiver</Button>}
                </Stack>
              )}
              {mode && (
                <Stack spacing={2}>
                  <Typography variant="body2">{mode === "disable" ? "Confirmez avec votre mot de passe et un code actuel pour désactiver." : "Confirmez avec votre mot de passe et un code actuel : les anciens codes de secours cesseront de fonctionner."}</Typography>
                  <TextField label="Mot de passe" type="password" size="small" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
                  <TextField label="Code de l'application" size="small" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" inputProps={{ maxLength: 12 }} />
                  <Stack direction="row" spacing={1}>
                    <Button variant="contained" color={mode === "disable" ? "error" : "primary"} disabled={busy || !password || code.trim().length < 6} onClick={mode === "disable" ? disable : regen}>Confirmer</Button>
                    <Button onClick={() => { setMode(null); setPassword(""); setCode(""); }}>Annuler</Button>
                  </Stack>
                </Stack>
              )}
            </>
          )}
        </Stack>
      </Paper>
      {node}
    </>
  );
}
