# ReplyFlow — Instagram Comment-to-DM Automation SaaS

[![Deploy to Heroku](https://www.herokucdn.com/deploy/button.svg)](https://heroku.com/deploy?template=https://github.com/KaushalSonkar/autodms)

A production-oriented, multi-user SaaS platform that lets creators and businesses connect their **Instagram Creator or Business account** via official **Meta Instagram OAuth**, choose a specific **Reel**, configure comment trigger keywords, and automatically send compliant private DM replies using Meta's official **Private Replies API**.

> **Zero fake data policy:** No mock Instagram accounts, fabricated Reels, simulated comments, or fake delivery analytics are used in runtime mode. If Meta credentials are not configured, the dashboard truthfully reports the missing setup variables and disables OAuth initiation until configured.

---

## Architecture Overview

```text
instagram-auto-dm/
├── frontend/                   # Next.js 15 (App Router), TypeScript, Tailwind CSS v4, Lucide
│   └── src/
│       ├── app/                # Landing, Auth, Legal, Protected Dashboard pages
│       ├── components/         # Providers (Theme, Toast, Auth), UI primitives
│       └── lib/                # Typed API client (cookie + CSRF), shared TS types
├── backend/                    # Python 3.13, FastAPI, PyMongo, MongoDB Atlas
│   ├── app/
│   │   ├── api/                # auth, instagram, automations, dashboard & logs routers
│   │   ├── core/               # config, MongoDB client/indexes, security (Argon2id + Fernet), CSRF, rate limit
│   │   ├── models/             # MongoDB collection constants & ID helpers
│   │   ├── schemas/            # Pydantic v2 request/response schemas
│   │   ├── services/           # Meta API client, keyword matcher, automation engine, workers, email
│   │   └── webhooks/           # Verified Meta Instagram webhook endpoint
│   ├── tests/                  # Pytest suite with mongomock + respx mocking Meta HTTP calls
│   ├── Dockerfile
│   └── Procfile                # Standalone backend deployment configuration
├── Dockerfile                  # Single-service Railway Dockerfile (Next.js + FastAPI combined)
├── start.sh                    # Container supervisor starting FastAPI + Next.js
├── railway.json                # Railway single-app config (healthcheck: /api/health)
├── docker-compose.yml          # Local MongoDB 7 + single combined app container
├── .env.example
└── README.md
```

### Security Highlights
- **Authentication:** Argon2id password hashing, opaque server-side session tokens stored as SHA-256 hashes in `user_sessions`, `HttpOnly` + `SameSite=Lax` cookies (`Secure` in production), full revocation on logout and password reset.
- **CSRF Protection:** Double-submit `X-CSRF-Token` verification on all cookie-authenticated unsafe requests (`POST`/`PUT`/`PATCH`/`DELETE`), plus single-use DB-backed `oauth_states` bound to the authenticated user session.
- **Token Security:** Long-lived Instagram OAuth tokens are encrypted at rest with **Fernet** (`ENCRYPTION_KEY`) and **never** returned to the frontend or written to logs.
- **Webhook Security:** `GET` handshake uses constant-time `hub.verify_token` comparison. `POST` payloads fail closed if `META_APP_SECRET` is unset and require valid HMAC-SHA256 `X-Hub-Signature-256`.
- **Multi-Tenant Isolation:** Every database query is scoped to `auth.user.id`. An Instagram account (`instagram_user_id`) is uniquely bound to one workspace to prevent cross-tenant webhook leakage.
- **Rate Limiting:** Sliding-window per-IP rate limiting middleware (tighter on `/api/auth/*`). *Note: For multi-worker / multi-dyno horizontal scaling, back the rate limiter with Redis.*

---

## Meta API Research, Limitations & App Review Requirements

This platform targets the **Instagram API with Instagram Login** (Business Login for Instagram) using `graph.instagram.com` — meaning both **Instagram Creator** and **Business** accounts can connect **without requiring a linked Facebook Page**.

### Default Graph API Version
Configured via `META_GRAPH_API_VERSION` (default: `v25.0`, active until July 29, 2028; Meta's newest active versions include `v25.0`–`v27.0`). Update `META_GRAPH_API_VERSION` in `.env` as Meta releases newer versions.

### Minimum Required Scopes (post-Jan 2025 Meta scope names)
1. `instagram_business_basic` — read profile and media/Reels metadata.
2. `instagram_business_manage_comments` — receive comment webhooks and read Reel comments for polling fallback.
3. `instagram_business_manage_messages` — send Private Replies via `POST /{ig-user-id}/messages`.

### Important Platform Constraints (Documented Honestly)
1. **Reel Comment Webhooks Caveat:** Meta's official *Set Up Webhooks for Instagram* documentation notes limitations around live broadcast / Reel edge cases (*"Reels are not supported"* for live IG Media comment webhooks, and certain ad-boosted, collaborative, or Development-mode Reels may skip real-time webhook notifications). While organic public professional Reel comments (`media_product_type: "REELS"`) trigger the `comments` webhook field once approved, **ReplyFlow implements both**:
   - Official verified webhook ingestion (`POST /api/webhooks/instagram`) + automatic `subscribed_apps` registration on connect.
   - **Compliant background polling fallback** (`GET /{ig-media-id}/comments`, default every 120s) + a manual **Sync Comments** button, with DB uniqueness constraints preventing duplicate DMs.
2. **Private Replies API Rules:**
   - Endpoint: `POST https://graph.instagram.com/{version}/{ig-user-id}/messages` with `{"recipient": {"comment_id": "..."}, "message": {"text": "..."}}`.
   - **7-day window:** Replies must be sent within 7 days of the comment's creation timestamp (older comments are logged as `skipped`).
   - **One reply per comment:** Enforced locally via unique database checks across automations on the same account.
   - **1,000-character limit** for text messages.
   - Does **not** open a 24-hour free-form messaging window until the user replies to your DM.
3. **Development Mode vs. Live Production (App Review):**
   - In **Development Mode**, OAuth, webhooks, and private replies work only for accounts assigned an Instagram Tester role in your Meta App Dashboard.
   - For public SaaS users, your Meta App must complete **Business Verification** and **App Review** for **Advanced Access** on `instagram_business_basic`, `instagram_business_manage_comments`, and `instagram_business_manage_messages`.
   - Meta requires **HTTPS** URLs for OAuth Redirect URIs and Webhook Callback URLs. For local testing against live Meta APIs, use a tunnel such as Cloudflare Tunnel or ngrok.
4. **Personal Accounts Unsupported:** Meta retired Basic Display API; only **Creator** and **Business** professional accounts are supported.
5. **Token Lifetime & Auto-Refresh:** Short-lived tokens (1 hour) are immediately exchanged server-side for long-lived tokens (60 days). A background worker automatically refreshes tokens that are at least 24 hours old and within `15` days of expiration.

---

## Meta Developer App Setup Instructions

1. Go to [Meta for Developers](https://developers.facebook.com/apps) → **Create App** → Choose **Other** → **Business** (or the Instagram Business use case).
2. Add the **Instagram** product → open **API setup with Instagram Login**.
3. Copy your **Instagram App ID** (`META_APP_ID`) and **Instagram App Secret** (`META_APP_SECRET`).
   *(Do not commit these values to Git.)*
4. Under **Business login settings** → **OAuth redirect URIs**, add your exact HTTPS callback URL:
   - Local with tunnel: `https://<your-tunnel-domain>/api/instagram/callback`
   - Production: `https://<your-app-domain>/api/instagram/callback`
   - Set `META_REDIRECT_URI` to this exact string (must match character-for-character).
5. Under **Webhooks** (Instagram object):
   - Callback URL: `https://<your-app-domain>/api/webhooks/instagram`
   - Verify Token: any strong random string matching `META_WEBHOOK_VERIFY_TOKEN`
   - Subscribe to fields: **`comments`** and **`messages`**.
6. Under **App Roles → Roles**, add your Instagram Creator/Business account as an **Instagram Tester**, then accept the invite inside Instagram Settings → Website Permissions → Apps and Websites → Tester Invites.
7. Publish `/privacy` and `/terms` URLs in App Settings → Basic before submitting for App Review.

---

## Environment Variables

Copy `.env.example` to `.env` (and/or `backend/.env`):

```bash
# Generate SECRET_KEY:
python -c "import secrets; print(secrets.token_urlsafe(48))"

# Generate ENCRYPTION_KEY:
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Required variables:
- `DATABASE_URL` — PostgreSQL URL (`postgresql+psycopg://user:pass@host:5432/instadms`)
- `SECRET_KEY` — 32+ char random secret
- `ENCRYPTION_KEY` — valid Fernet key
- `META_APP_ID`
- `META_APP_SECRET`
- `META_REDIRECT_URI`
- `META_WEBHOOK_VERIFY_TOKEN`
- `META_GRAPH_API_VERSION` (default `v25.0`)

Optional SMTP variables (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS`) enable real password reset emails. Without SMTP in development, reset URLs are printed only to backend stdout (never returned in API JSON).

---

## Local Installation (Windows PowerShell)

### Prerequisites
- Python **3.13**
- Node.js **20+** (tested on v24.14.0)
- PostgreSQL **16+** (recommended for production parity), **OR** temporary SQLite file for quick local dev without Postgres

### 1. Backend Setup
```powershell
cd instagram-auto-dm\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Copy and edit environment variables
Copy-Item ..\.env.example .env
# Edit .env with SECRET_KEY, ENCRYPTION_KEY, DATABASE_URL, and Meta credentials.
# Quick local dev without PostgreSQL installed:
#   DATABASE_URL=sqlite:///./instadms_dev.db

# Run database migrations
alembic upgrade head

# Start FastAPI backend on http://127.0.0.1:8000
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup (new PowerShell window)
```powershell
cd instagram-auto-dm\frontend
npm install
npm run dev
```

Open `http://localhost:3000`. Next.js automatically proxies `/api/*` to `BACKEND_URL` (`http://127.0.0.1:8000`), keeping session cookies and CSRF tokens same-origin.

### 3. Docker Compose (Optional, recommended when Docker is installed)
```powershell
cd instagram-auto-dm
Copy-Item .env.example .env
# Edit .env with real SECRET_KEY, ENCRYPTION_KEY, and META_* vars
docker compose up --build
```

---

## Railway Deployment (Single-App with MongoDB Atlas!)

Deploy **both Next.js frontend and FastAPI backend in ONE Railway app** backed by **MongoDB Atlas**.

1. **MongoDB Atlas Setup:**
   - Rotate/set a strong database user password (do not put `>` typos before `@`).
   - Under **Network Access**, add `0.0.0.0/0` so Railway containers can connect.
   - Copy your connection string (`mongodb://...` or `mongodb+srv://...`).
2. In [Railway](https://railway.com), create a **New Project**:
   - **Add App service:** `+ New` → `GitHub Repo` → select `KaushalSonkar/autodms` (**leave Root Directory empty / `/`**).
   - **Settings → Networking → Generate Domain** (gives you `https://<your-app>.up.railway.app`).
3. Add these **Variables** on the App service (Railway automatically derives `FRONTEND_URL`, `CORS_ORIGINS`, and `META_REDIRECT_URI` from `RAILWAY_PUBLIC_DOMAIN`!):
   - `MONGODB_URL` = *(your MongoDB Atlas URI — **never commit it to Git**)*
   - `MONGODB_DB_NAME` = `replyflow`
   - `ENVIRONMENT` = `production`
   - `COOKIE_SECURE` = `true`
   - `SECRET_KEY` = *(32+ char random string)*
   - `ENCRYPTION_KEY` = *(valid Fernet key)*
   - `META_WEBHOOK_VERIFY_TOKEN` = *(any strong random string)*
   - `META_GRAPH_API_VERSION` = `v25.0`
   - `META_APP_ID` / `META_APP_SECRET` *(add once your Meta App is created, then redeploy)*
4. Use these single-domain HTTPS URLs in Meta Developer App:
   - **OAuth Redirect URI:** `https://<your-app>.up.railway.app/api/instagram/callback`
   - **Webhook Callback URL:** `https://<your-app>.up.railway.app/api/webhooks/instagram`
   - **Privacy Policy URL:** `https://<your-app>.up.railway.app/privacy`
   - **Terms URL:** `https://<your-app>.up.railway.app/terms`

*(Unique, lookup, and TTL indexes are created automatically on startup by `init_db()` — no manual migration commands needed.)*

---

## Heroku Deployment (Single-Dyno Container + MongoDB Atlas)

[![Deploy to Heroku](https://www.herokucdn.com/deploy/button.svg)](https://heroku.com/deploy?template=https://github.com/KaushalSonkar/autodms)

Deploy **both Next.js frontend and FastAPI backend in ONE Heroku dyno** using `app.json` + `heroku.yml` + `Dockerfile` + `start.sh` (backed by MongoDB Atlas — no Heroku Postgres add-on needed).

1. Create a Heroku app (Dashboard or CLI):
   ```bash
   heroku create your-replyflow-app
   heroku stack:set container -a your-replyflow-app
   ```
   *(If deploying via Heroku Dashboard → **Deploy → GitHub**, still run `heroku stack:set container -a your-replyflow-app` once so Heroku uses `heroku.yml` and `Dockerfile`!)*
2. Set **Config Vars** (Settings → Reveal Config Vars, or via CLI):
   ```bash
   heroku config:set -a your-replyflow-app \
     MONGODB_URL="mongodb+srv://<username>:<password>@<cluster>.mongodb.net/replyflow?retryWrites=true&w=majority" \
     MONGODB_DB_NAME="replyflow" \
     ENVIRONMENT="production" \
     COOKIE_SECURE="true" \
     FRONTEND_URL="https://your-replyflow-app-<hash>.herokuapp.com" \
     SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" \
     ENCRYPTION_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" \
     META_WEBHOOK_VERIFY_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')" \
     META_GRAPH_API_VERSION="v25.0"
   ```
   *(Add `META_APP_ID` and `META_APP_SECRET` once your Meta Developer App is ready. `CORS_ORIGINS` and `META_REDIRECT_URI` auto-derive from `FRONTEND_URL`!)*
3. Ensure **MongoDB Atlas → Network Access** allows `0.0.0.0/0` (Heroku dynos use dynamic IPs).
4. Deploy `KaushalSonkar/autodms` (`main` branch) from **Heroku Dashboard → Deploy → GitHub** (or `git push heroku main`).
5. Use these single-domain URLs in Meta Developer App:
   - **OAuth Redirect URI:** `https://<your-heroku-app>.herokuapp.com/api/instagram/callback`
   - **Webhook Callback URL:** `https://<your-heroku-app>.herokuapp.com/api/webhooks/instagram`
   - **Privacy Policy URL:** `https://<your-heroku-app>.herokuapp.com/privacy`
   - **Terms URL:** `https://<your-heroku-app>.herokuapp.com/terms`

---

## REST API Overview

Interactive OpenAPI docs are available when the backend is running at:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Health check |
| `POST` | `/api/auth/register` | Create user account + session |
| `POST` | `/api/auth/login` | Authenticate user + session cookies |
| `POST` | `/api/auth/logout` | Revoke session & clear cookies |
| `GET` / `PATCH` | `/api/auth/me` | Current user & CSRF token / update profile |
| `POST` | `/api/auth/change-password` | Update password & revoke other sessions |
| `POST` | `/api/auth/forgot-password` | Neutral password reset request |
| `POST` | `/api/auth/reset-password` | Single-use token reset + revoke sessions |
| `GET` | `/api/instagram/connect-url` | Generate CSRF-safe Meta OAuth authorize URL |
| `GET` | `/api/instagram/callback` | Handle Meta OAuth callback, encrypt token, subscribe webhooks |
| `GET` | `/api/instagram/accounts` | List connected accounts (never returns tokens) |
| `POST` | `/api/instagram/accounts/{id}/refresh-token` | Refresh 60-day long-lived token |
| `POST` | `/api/instagram/accounts/{id}/subscribe-webhooks` | Re-subscribe account to webhook events |
| `DELETE` | `/api/instagram/accounts/{id}` | Disconnect account & purge token/automations |
| `GET` | `/api/instagram/accounts/{id}/reels` | Fetch live paginated Reels/media from Meta API |
| `GET` / `POST` | `/api/automations` | List (search/filter) or create automation |
| `GET` / `PATCH` / `DELETE` | `/api/automations/{id}` | Retrieve, edit, or delete automation |
| `POST` | `/api/automations/{id}/start` | Activate draft automation |
| `POST` | `/api/automations/{id}/pause` | Pause active automation |
| `POST` | `/api/automations/{id}/resume` | Resume paused automation |
| `POST` | `/api/automations/{id}/poll` | Trigger compliant manual comment sync |
| `GET` | `/api/dashboard/stats` | Aggregated user-scoped KPI counts |
| `GET` | `/api/logs` | Paginated, filterable delivery audit logs |
| `GET` | `/api/system/status` | Non-secret integration readiness flags |
| `GET` | `/api/webhooks/instagram` | Meta webhook verification handshake |
| `POST` | `/api/webhooks/instagram` | HMAC-verified Instagram comment event receiver |

---

## Testing

### Backend Unit & Integration Tests
```powershell
cd instagram-auto-dm\backend
.\.venv\Scripts\python.exe -m pytest -v
```

Covers keyword matching, Auth/CSRF/password-reset lifecycle, OAuth state/exchange/encryption/replay prevention, Reels pagination, multi-tenant isolation, webhook verification & HMAC signature enforcement, 7-day private reply window & deduplication, and polling fallback error handling.

### Frontend Typecheck & Production Build
```powershell
cd instagram-auto-dm\frontend
npm run typecheck
npm run build
```

### Database Migration Verification
```powershell
cd instagram-auto-dm\backend
alembic upgrade head
alembic downgrade base
alembic upgrade head
```
