import { useMemo, useState, type FormEvent } from "react";
import { Link as RouterLink, useNavigate } from "react-router-dom";
import { Box, Button, Container, InputBase, Stack, Typography } from "@mui/material";
import { useAuth } from "../../services/auth";

// Palette : bleu route (identité de l'application), jaune des bus, vert « en ligne » repris du suivi.
const NAVY = "#0f1f55";
const ROAD = "#1d4ed8";
const BUS = "#ffc93c";
const LIVE = "#16a34a";
const PAPER = "#f7f8fb";
const INK = "#0b1535";

// Villes placées d'après leurs coordonnées réelles (projection simple) : le réseau garde la forme du pays, sans prétendre tracer les routes exactes.
const K = 26;
const at = (lat: number, lon: number): [number, number] => [30 + (lon - 12) * K, 30 + (5 - lat) * K];
const CITY = {
  Kinshasa: at(-4.32, 15.31), Matadi: at(-5.82, 13.46), Kananga: at(-5.9, 22.4), "Mbuji-Mayi": at(-6.15, 23.6), Lubumbashi: at(-11.66, 27.48),
  Kolwezi: at(-10.72, 25.47), Goma: at(-1.68, 29.22), Bukavu: at(-2.5, 28.85), Kisangani: at(0.52, 25.2),
} as const;
type City = keyof typeof CITY;
// [départ, arrivée, courbure, durée du trajet animé en secondes ; 0 = pas de bus]
const LINKS: [City, City, number, number][] = [
  ["Kinshasa", "Matadi", 10, 0], ["Kinshasa", "Kananga", -34, 22], ["Kananga", "Mbuji-Mayi", 8, 0], ["Mbuji-Mayi", "Lubumbashi", 30, 26],
  ["Kolwezi", "Lubumbashi", 14, 0], ["Kananga", "Kolwezi", 26, 0], ["Goma", "Bukavu", 8, 0], ["Goma", "Kisangani", -26, 18], ["Kisangani", "Kananga", 30, 0],
];
const curve = (from: City, to: City, bend: number) => {
  const [x1, y1] = CITY[from], [x2, y2] = CITY[to];
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
  const cx = mx - (dy / len) * bend, cy = my + (dx / len) * bend;
  return { d: `M${x1} ${y1} Q${cx} ${cy} ${x2} ${y2}`, mid: [0.25 * x1 + 0.5 * cx + 0.25 * x2, 0.25 * y1 + 0.5 * cy + 0.25 * y2] as [number, number] };
};
const LABEL_SIDE: Partial<Record<City, [number, "start" | "end" | "middle"]>> = { Matadi: [-14, "end"], Kinshasa: [-14, "end"], Kisangani: [-14, "end"], Kananga: [-14, "end"], Lubumbashi: [14, "start"], Goma: [14, "start"], Bukavu: [14, "start"], "Mbuji-Mayi": [14, "start"] };

/** Le réseau de lignes d'un pays entier : des bus circulent de Kinshasa à Lubumbashi, de Goma à Matadi. */
function RouteIllustration() {
  const still = useMemo(() => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches, []);
  const links = useMemo(() => LINKS.map(([f, t, b, dur]) => ({ ...curve(f, t, b), dur })), []);
  return (
    <Box component="svg" viewBox="0 0 560 540" role="img" aria-label="Illustration : des bus circulent sur un réseau de lignes entre les grandes villes de la République démocratique du Congo" sx={{ width: "100%", height: "auto", display: "block" }}>
      {links.map((l, i) => <path key={`b${i}`} d={l.d} fill="none" stroke="#fff" strokeOpacity=".14" strokeWidth="12" strokeLinecap="round" />)}
      {links.map((l, i) => <path key={`l${i}`} d={l.d} fill="none" stroke="#fff" strokeOpacity=".5" strokeWidth="2.5" strokeLinecap="round" strokeDasharray="2 9" />)}
      {(Object.keys(CITY) as City[]).map((c) => {
        const [x, y] = CITY[c]; const [dx, anchor] = LABEL_SIDE[c] ?? [0, "middle"];
        return (
          <g key={c}>
            <circle cx={x} cy={y} r="7" fill={NAVY} stroke="#fff" strokeWidth="3" />
            <text x={x + dx} y={dx === 0 ? y + 26 : y + 5} textAnchor={anchor} fill="#fff" stroke={NAVY} strokeWidth="5" paintOrder="stroke" strokeLinejoin="round" fontSize="15" fontWeight="700">{c}</text>
          </g>
        );
      })}
      {links.filter((l) => l.dur > 0).map((l, i) => (
        <g key={`bus${i}`} transform={still ? `translate(${l.mid[0]} ${l.mid[1]})` : undefined}>
          <circle r="20" fill={LIVE} fillOpacity=".25">{!still && <animate attributeName="r" values="12;26;12" dur="2.4s" repeatCount="indefinite" />}</circle>
          <circle r="11" fill={BUS} stroke="#fff" strokeWidth="3" />
          {!still && <animateMotion dur={`${l.dur}s`} begin={`-${i * 7}s`} repeatCount="indefinite" path={l.d} rotate="0" />}
        </g>
      ))}
      <g transform="translate(14 14)">
        <rect width="196" height="46" rx="8" fill="#fff" />
        <circle cx="20" cy="23" r="6" fill={LIVE} />
        <text x="36" y="20" fontSize="13" fontWeight="700" fill={INK}>3 bus en ligne</text>
        <text x="36" y="36" fontSize="12" fill="#475569">signal à l'instant</text>
      </g>
      <text x="548" y="530" textAnchor="end" fontSize="11" fill="#fff" fillOpacity=".6">Exemple illustré : réseau schématique</text>
    </Box>
  );
}

function TrackBox() {
  const nav = useNavigate();
  const [code, setCode] = useState("");
  const go = (e: FormEvent) => { e.preventDefault(); const c = code.trim(); if (c) nav(`/suivi/${encodeURIComponent(c)}`); };
  return (
    <Box component="form" onSubmit={go} sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "center" }}>
      <InputBase
        value={code} onChange={(e) => setCode(e.target.value)} placeholder="Code de suivi imprimé sur le billet" inputProps={{ "aria-label": "Code de suivi du billet", autoCapitalize: "off", autoCorrect: "off" }}
        sx={{ flex: "1 1 260px", bgcolor: "#fff", border: "2px solid #cbd5e1", borderRadius: 2, px: 2, py: 1, fontSize: 16, "&.Mui-focused": { borderColor: ROAD } }}
      />
      <Button type="submit" variant="contained" size="large" disabled={!code.trim()} sx={{ bgcolor: NAVY, "&:hover": { bgcolor: INK } }}>Voir le bus</Button>
    </Box>
  );
}

const FEATURES: [string, string][] = [
  ["Vente de billets", "Au guichet, le billet sort avec un QR code signé et un PDF imprimable. Un siège ne peut être vendu qu'une fois, même quand deux agents vendent en même temps."],
  ["Embarquement par scan", "L'agent scanne le billet à la montée. Un billet déjà utilisé, annulé ou d'un autre voyage est refusé avec la raison."],
  ["Manifestes de voyage", "La liste des passagers est figée au départ et exportée en PDF, prête pour le contrôle."],
  ["Suivi du bus en direct", "Le téléphone du chauffeur envoie la position du bus. L'agence voit tous ses bus sur une carte, avec vitesse, distance et rejeu du trajet."],
  ["Lien de suivi pour les passagers", "Chaque voyage a un lien public, imprimé sur le billet ou partagé par WhatsApp. Il ne montre que la position du bus."],
  ["Plusieurs agences, plusieurs rôles", "Administrateur, responsable d'agence, agent de billetterie, agent d'embarquement, chauffeur : chacun voit et fait uniquement ce qui le concerne."],
];

const WHO: [string, string][] = [
  ["Compagnie", "Pilote les agences, la flotte, les voyages et les comptes. Les données de chaque compagnie sont séparées de celles des autres."],
  ["Agence", "Vend les billets, suit les bus de son agence et gère son équipe."],
  ["Chauffeur", "Démarre le suivi sur son téléphone, y compris écran verrouillé avec l'application Android. Sans réseau, les positions sont gardées puis envoyées au retour du signal."],
  ["Passager", "Ouvre le lien du billet et voit où est le bus."],
];

export default function LandingPage() {
  const { me } = useAuth();
  const app = me ? { to: "/", label: "Ouvrir l'application" } : { to: "/login", label: "Se connecter" };
  return (
    <Box sx={{ bgcolor: PAPER, color: INK, minHeight: "100vh" }}>
      <Box component="header" sx={{ bgcolor: NAVY, color: "#fff" }}>
        <Container maxWidth="lg" sx={{ py: 1.5, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Typography fontWeight={800} fontSize={20} letterSpacing="-0.01em">Transit SaaS</Typography>
          <Button component={RouterLink} to={app.to} variant="outlined" sx={{ color: "#fff", borderColor: "rgba(255,255,255,.5)", "&:hover": { borderColor: "#fff" } }}>{app.label}</Button>
        </Container>
      </Box>

      <Box component="section" sx={{ bgcolor: NAVY, color: "#fff", pb: { xs: 6, md: 9 }, pt: { xs: 3, md: 6 } }}>
        <Container maxWidth="lg">
          <Stack direction={{ xs: "column", md: "row" }} spacing={{ xs: 4, md: 6 }} alignItems="center">
            <Box sx={{ flex: { md: "1 1 50%" }, maxWidth: 560 }}>
              <Typography component="h1" sx={{ fontSize: { xs: 38, md: 56 }, fontWeight: 800, lineHeight: 1.04, letterSpacing: "-0.03em" }}>
                Vendez vos billets, embarquez vos passagers, suivez vos bus.
              </Typography>
              <Typography sx={{ mt: 2.5, fontSize: { xs: 17, md: 19 }, lineHeight: 1.55, color: "rgba(255,255,255,.82)", maxWidth: 480 }}>
                Une seule plateforme pour les compagnies de transport interurbain, sur toutes les lignes du pays : billetterie, contrôle à la montée et position du bus en temps réel.
              </Typography>
              <Stack direction="row" spacing={1.5} sx={{ mt: 4 }} flexWrap="wrap" useFlexGap>
                <Button component={RouterLink} to={app.to} size="large" variant="contained" sx={{ bgcolor: BUS, color: INK, fontWeight: 800, px: 3.5, "&:hover": { bgcolor: "#ffd666" } }}>{app.label}</Button>
                <Button href="#suivre" size="large" sx={{ color: "#fff", border: "1px solid rgba(255,255,255,.4)", px: 3 }}>Suivre un bus</Button>
              </Stack>
            </Box>
            <Box sx={{ flex: { md: "1 1 50%" }, width: "100%", maxWidth: 600 }}><RouteIllustration /></Box>
          </Stack>
        </Container>
      </Box>

      <Box component="section" id="suivre" sx={{ bgcolor: "#e8edf8", py: { xs: 4, md: 5 } }}>
        <Container maxWidth="lg">
          <Stack direction={{ xs: "column", md: "row" }} spacing={{ xs: 2, md: 6 }} alignItems={{ md: "center" }}>
            <Box sx={{ flex: { md: "0 1 420px" } }}>
              <Typography component="h2" fontWeight={800} fontSize={24} letterSpacing="-0.02em">Vous attendez un bus&nbsp;?</Typography>
              <Typography color="text.secondary" sx={{ mt: 0.5 }}>Entrez le code de suivi imprimé sur votre billet, ou ouvrez le lien que la compagnie vous a envoyé.</Typography>
            </Box>
            <Box sx={{ flex: { md: 1 } }}><TrackBox /></Box>
          </Stack>
        </Container>
      </Box>

      <Container maxWidth="lg" component="section" sx={{ py: { xs: 6, md: 10 } }}>
        <Typography component="h2" sx={{ fontSize: { xs: 28, md: 38 }, fontWeight: 800, letterSpacing: "-0.025em", maxWidth: 640 }}>Ce que la plateforme fait pour vous</Typography>
        <Box sx={{ mt: 4, borderTop: `2px solid ${INK}` }}>
          {FEATURES.map(([t, d]) => (
            <Stack key={t} direction={{ xs: "column", md: "row" }} spacing={{ xs: 0.5, md: 4 }} sx={{ py: 2.5, borderBottom: "1px solid #cbd5e1" }}>
              <Typography component="h3" fontWeight={800} fontSize={19} sx={{ flex: { md: "0 0 300px" } }}>{t}</Typography>
              <Typography sx={{ flex: { md: 1 }, color: "#334155", lineHeight: 1.6, maxWidth: 640 }}>{d}</Typography>
            </Stack>
          ))}
        </Box>
      </Container>

      <Box component="section" sx={{ bgcolor: "#fff", py: { xs: 6, md: 9 } }}>
        <Container maxWidth="lg">
          <Typography component="h2" sx={{ fontSize: { xs: 28, md: 38 }, fontWeight: 800, letterSpacing: "-0.025em" }}>Pensé pour chaque personne du voyage</Typography>
          <Box sx={{ mt: 4, display: "grid", gap: 4, gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", md: "repeat(4, 1fr)" } }}>
            {WHO.map(([t, d]) => (
              <Box key={t} sx={{ borderLeft: `4px solid ${BUS}`, pl: 2 }}>
                <Typography component="h3" fontWeight={800} fontSize={20}>{t}</Typography>
                <Typography sx={{ mt: 0.75, color: "#334155", lineHeight: 1.6 }}>{d}</Typography>
              </Box>
            ))}
          </Box>
        </Container>
      </Box>

      <Box component="section" sx={{ bgcolor: ROAD, color: "#fff", py: { xs: 5, md: 7 } }}>
        <Container maxWidth="lg" sx={{ display: "flex", flexDirection: { xs: "column", md: "row" }, gap: 3, alignItems: { md: "center" }, justifyContent: "space-between" }}>
          <Typography component="h2" sx={{ fontSize: { xs: 26, md: 34 }, fontWeight: 800, letterSpacing: "-0.02em", maxWidth: 560 }}>Votre compagnie a déjà un compte&nbsp;? Connectez-vous et reprenez la route.</Typography>
          <Button component={RouterLink} to={app.to} size="large" variant="contained" sx={{ bgcolor: BUS, color: INK, fontWeight: 800, px: 4, alignSelf: { xs: "flex-start", md: "center" }, "&:hover": { bgcolor: "#ffd666" } }}>{app.label}</Button>
        </Container>
      </Box>

      <Box component="footer" sx={{ bgcolor: NAVY, color: "rgba(255,255,255,.7)", py: 3 }}>
        <Container maxWidth="lg"><Typography variant="body2">Transit SaaS · billetterie et suivi pour le transport interurbain</Typography></Container>
      </Box>
    </Box>
  );
}
