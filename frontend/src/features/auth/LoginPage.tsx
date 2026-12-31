import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { Alert, Box, Button, Paper, Stack, TextField, Typography } from "@mui/material";
import { ApiError } from "../../services/api";
import { useAuth } from "../../services/auth";

export default function LoginPage() {
  const { me, login, loginMfa } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);  // seconde étape : code de l'application d'authentification
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (me) return <Navigate to={me.is_platform_admin ? "/platform" : "/"} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      if (mfaToken) {
        const u = await loginMfa(mfaToken, code.trim());
        nav(u.is_platform_admin ? "/platform" : "/", { replace: true });
        return;
      }
      const r = await login(email.trim(), password);
      if ("mfaToken" in r) { setMfaToken(r.mfaToken); setPassword(""); return; }
      nav(r.me.is_platform_admin ? "/platform" : "/", { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.code === "mfa_expired") { setMfaToken(null); setCode(""); }
      setError(err instanceof ApiError ? err.message : "Connexion impossible.");
    } finally { setBusy(false); }
  };

  return (
    <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2, background: "linear-gradient(135deg,#1e3a8a,#1d4ed8 55%,#3b82f6)" }}>
      <Paper component="form" onSubmit={submit} sx={{ p: 4, width: "100%", maxWidth: 400 }}>
        <Typography variant="h5" fontWeight={800} color="primary">Transit SaaS</Typography>
        <Typography color="text.secondary" sx={{ mb: 3 }}>{mfaToken ? "Vérification en deux étapes" : "Billetterie et gestion des voyages interurbains"}</Typography>
        <Stack spacing={2}>
          {error && <Alert severity="error">{error}</Alert>}
          {mfaToken ? (
            <>
              <Typography variant="body2" color="text.secondary">Saisissez le code à 6 chiffres affiché par votre application d'authentification, ou un code de secours.</Typography>
              <TextField label="Code de vérification" value={code} onChange={(e) => setCode(e.target.value)} required autoFocus autoComplete="one-time-code"
                inputProps={{ inputMode: "text", maxLength: 12, style: { letterSpacing: 4, fontSize: 20 } }} />
              <Button type="submit" variant="contained" size="large" disabled={busy || code.trim().length < 6}>{busy ? "Vérification…" : "Valider"}</Button>
              <Button onClick={() => { setMfaToken(null); setCode(""); setError(null); }}>Retour</Button>
            </>
          ) : (
            <>
              <TextField label="Adresse e-mail" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus autoComplete="username" />
              <TextField label="Mot de passe" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
              <Button type="submit" variant="contained" size="large" disabled={busy}>{busy ? "Connexion…" : "Se connecter"}</Button>
            </>
          )}
        </Stack>
      </Paper>
    </Box>
  );
}
