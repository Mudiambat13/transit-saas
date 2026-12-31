# Transit SaaS — billetterie et gestion de voyages interurbains

SaaS B2B multi-tenant : agences, bus, voyages, vente de billets au guichet (ticket 80 mm en PDF + QR), embarquement par scan QR, manifestes prévisionnel et définitif figé, suivi GPS des bus (web + application Android), gestion d'équipe déléguée et sécurité des sessions. Interface en français.

| Dossier | Contenu |
|---|---|
| `backend/` | API Django 5 + DRF (comptes, compagnies, agences, flotte, voyages, billetterie, embarquement, manifestes, rapports, audit, suivi) |
| `frontend/` | Application React 18 + TypeScript + MUI + Vite (dont page d'accueil `/accueil`) |
| `android/` | Application Android de suivi GPS pour chauffeurs (Kotlin) |
| `docs/` | `ARCHITECTURE.md`, `DATA_MODEL.md` |

Voir `docs/ARCHITECTURE.md` (décisions, sécurité, concurrence) et `docs/DATA_MODEL.md` (ERD).

## Démarrage rapide (développement, sans Docker)
```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements/dev.txt
export DJANGO_DEBUG=1 DJANGO_SECRET_KEY=dev-key-at-least-32-characters-long-xx
python manage.py migrate
python manage.py seed_demo          # données de démonstration (DEBUG uniquement)
python manage.py runserver          # http://localhost:8000

# Frontend (autre terminal)
cd frontend
npm install
npm run dev                         # http://localhost:5173 (proxy /api → :8000)
```
Comptes de démo (mot de passe `Demo12345!`) : `superadmin@transit.local` (Super Admin), `admin@trans-katanga.local`, `guichet@trans-katanga.local`, `embarquement@trans-katanga.local`, `chauffeur@trans-katanga.local` (suivi GPS), `gestionnaire@trans-katanga.local` (responsable d'agence : gère son équipe).

La caméra du scanner exige **HTTPS ou localhost** (règle des navigateurs). Pour tester sur téléphone, servez l'app en HTTPS.

## Page d'accueil
La page publique `/accueil` est la porte d'entrée (un visiteur non connecté arrivant sur `/` y est envoyé) : présentation, connexion, et recherche d'un bus par code de suivi.

## Suivi GPS du bus
Côté agence (page « Suivi en direct ») : carte vivante, filtres, bus cliquables, statistiques (distance, durée, vitesses), rejeu du parcours, suivi automatique du bus, lien passagers copiable ou partageable par WhatsApp. Côté chauffeur : vitesse, cap, précision, carte personnelle, journal d'envoi et état du réseau.
1. *Flotte → Chauffeurs* : lier la fiche du chauffeur (ou de son adjoint) à son compte utilisateur (rôle « Chauffeur / contrôleur »), puis l'affecter au voyage.
2. Le chauffeur ouvre l'application sur son téléphone (HTTPS obligatoire), menu **Mode chauffeur (GPS)**, choisit le voyage et démarre le suivi. Téléphone branché, écran allumé, page ouverte.
3. La compagnie suit les bus sur **Suivi en direct**. Le lien passagers (`/suivi/<code>`) s'affiche sur la fiche de suivi ; il est aussi imprimé sur les billets PDF si `PUBLIC_BASE_URL` est défini.
4. Planifier la purge : `python manage.py purge_tracking --days 90`.
Pour un suivi fiable **écran verrouillé**, utilisez l'application Android du dossier `android/` (même API, voir `android/README.md`). Détails et limites : `docs/ARCHITECTURE.md`.

## Double authentification et alertes
- **2FA** : chaque utilisateur peut l'activer dans *Sécurité (2FA)* (QR code + application d'authentification, 10 codes de secours). La compagnie peut l'imposer à ses administrateurs et responsables d'agence (*Compagnie → Sécurité et alertes*) ; `REQUIRE_2FA_PLATFORM_ADMINS=1` l'impose aux Super Admins. Téléphone perdu : l'administrateur réinitialise le compte depuis *Utilisateurs*. Détails : `docs/ARCHITECTURE.md`.
- **Alertes** : la cloche en haut de l'écran signale les départs en retard, les pertes de signal GPS et les arrivées dépassées (seuils réglables par compagnie). La page de suivi passagers affiche le retard et une arrivée estimée (horaire prévu + retard au départ, pas un calcul routier). Aucun SMS/WhatsApp n'est envoyé.

## Production (Docker Compose)
```bash
cp .env.example .env     # puis remplacer TOUS les secrets (DJANGO_SECRET_KEY, QR_SIGNING_KEY, POSTGRES_PASSWORD)
docker compose up -d --build
docker compose exec backend python manage.py createsuperuser   # puis cocher is_platform_admin dans /admin/
```
Application sur `http://localhost:8080`. En production : placer un reverse proxy HTTPS devant (ou activer `SECURE_SSL_REDIRECT=1` derrière un proxy qui envoie `X-Forwarded-Proto`), renseigner `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`.
Le premier Super Admin peut aussi se créer ainsi : `python manage.py shell -c "from apps.accounts.models import User; User.objects.create_user('vous@exemple.com','MotDePasseSolide!',is_platform_admin=True,is_staff=True,is_superuser=True)"`.

## Variables d'environnement
Voir `.env.example` (toutes commentées). `DJANGO_SECRET_KEY` est obligatoire hors mode debug.

## Tests
```bash
cd backend && pytest                       # 122 tests (SQLite ; PostgreSQL validé auparavant sur les 99 premiers) : isolation, billetterie, concurrence, scan, manifestes, permissions
cd backend && TEST_DB=postgres POSTGRES_HOST=localhost POSTGRES_PASSWORD=... pytest   # mêmes tests sur PostgreSQL (compte avec droit CREATEDB)
cd android && ./gradlew testDebugUnitTest   # 15 tests du cœur Kotlin (file, envoi par lots) — nécessite Android Studio/SDK
cd frontend && npm test     # fuseaux horaires, connexion, moteur de suivi GPS, double authentification, alertes (16 tests)
cd frontend && npm run build
```

## Sauvegarde PostgreSQL
```bash
docker compose exec db pg_dump -U transit transit | gzip > sauvegarde_$(date +%F).sql.gz
# Restauration
gunzip -c sauvegarde_XXXX.sql.gz | docker compose exec -T db psql -U transit transit
```
Planifier la sauvegarde (cron) et tester la restauration régulièrement.

## Parcours type
1. Super Admin : crée la compagnie + son administrateur initial, choisit l'offre.
2. Admin compagnie : agences, utilisateurs/rôles, bus (sièges générés), chauffeurs.
3. Voyage : création (brouillon) → *Ouvrir à la vente* → ventes au guichet (PDF/QR).
4. *Démarrer l'embarquement* → scanner (téléphone) → *Clôturer* : le manifeste définitif est figé et archivé.

## Limites connues du MVP
- Scan connecté uniquement (voir ARCHITECTURE.md) ; pas de paiement en ligne ni de vente publique.
- Rendu PDF vérifié ; le scanner doit être testé sur vos téléphones Android/navigateurs cibles (caméra, HTTPS).
- Suite complète (dont concurrence : ventes d'un même siège, capacité, scans simultanés) validée sur SQLite **et** PostgreSQL 16. Rejouez-la sur la version de PostgreSQL de votre hébergeur.
- Suivi GPS : la page web ne localise plus le téléphone écran verrouillé ; l'application Android (`android/`) la remplace, mais son APK n'a **pas** été compilé ni testé sur un appareil dans l'environnement de développement (voir `android/README.md`). Les fonds de carte OpenStreetMap exigent un accès Internet.
- Billet : mise en page vérifiée à l'écran (rendu PDF), pas encore testée sur une imprimante thermique réelle.
- Le code Kotlin de la seconde étape de connexion (2FA) n'a pas été compilé dans l'environnement de développement.
- Pas d'export CSV, pas de RLS PostgreSQL, pas de liste noire de refresh tokens (cf. compromis).
- Politique de conservation des données personnelles à définir avec la compagnie pilote.

## Billet imprimé (format ticket de caisse 80 mm)

Le PDF d'un billet reprend la mise en page d'un ticket thermique : en-tête de la compagnie (nom, mentions légales, adresse, téléphone, e-mail, ville de l'agence), « TRANSPORT PASSAGER », date de départ, heure d'embarquement, code de ligne (ex. LBMB-KLWZ), QR code, place réservée, n° de billet, passager, prix encadré, mode de paiement, montant en lettres, agent percepteur et encadré d'avis.
Tout vient des données de chaque compagnie ; rien n'est codé en dur. Réglages dans *Ma compagnie → Billet imprimé* (clés de `settings`) :
`legal_mentions`, `boarding_lead_minutes` (30 par défaut), `arrival_advice_minutes`, `ticket_validity_days`, `baggage_allowance_kg`, `ticket_notice`.
Les mentions de validité, de bagage et d'arrivée conseillée sont **imprimées seulement si renseignées** et sont informatives : le système ne les contrôle pas.
