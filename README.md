# ReplyFlow — Instagram Comment-to-DM Automation SaaS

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
├── backend/                    # Python 3.13, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL
│   ├── app/
│   │   ├── api/                # auth, instagram, automations, dashboard & logs routers
│   │   ├── core/               # config, database, security (Argon2id + Fernet), CSRF, rate limit
│   │   ├── models/             # PostgreSQL ORM models (users, sessions, accounts, automations, logs)
│   │   ├── schemas/            # Pydantic v2 request/response schemas
│   │   ├── services/           # Meta API client, keyword matcher, automation engine, workers, email
│   │   └── webhooks/           # Verified Meta Instagram webhook endpoint
│   ├── alembic/                # Database migrations (0001_initial_schema)
│   ├── tests/                  # Pytest suite with respx mocking outbound Meta HTTP calls
│   ├── Dockerfile
│   └── Procfile                # Heroku deployment configuration
├── docker-compose.yml          # PostgreSQL 17 + FastAPI backend + Next.js frontend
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

## Railway Deployment (Recommended All-in-One HTTPS Host)

Railway hosts PostgreSQL, the FastAPI backend (including background polling worker), and the Next.js frontend under one project with free HTTPS domains.

1. Push the project files (`backend/`, `frontend/`, `docker-compose.yml`, `.env.example`, `README.md`) to a GitHub repository.
2. In [Railway](https://railway.com), create a **New Project**:
   - **Add PostgreSQL** (`+ New` → `Database` → `Add PostgreSQL`).
   - **Add Backend service** (`+ New` → `GitHub Repo` → set **Root Directory** to `backend`). Railway detects `railway.json` + `Dockerfile`, runs `alembic upgrade head`, and starts Uvicorn on `${PORT}`. Generate a public domain under **Settings → Networking**.
   - **Add Frontend service** (`+ New` → `GitHub Repo` → set **Root Directory** to `frontend`). Generate a public domain under **Settings → Networking**.
3. Configure **Backend Variables**:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`
   - `ENVIRONMENT` = `production`
   - `COOKIE_SECURE` = `true`
   - `SECRET_KEY` = *(32+ char random string)*
   - `ENCRYPTION_KEY` = *(valid Fernet key)*
   - `FRONTEND_URL` = `https://<frontend-domain>.up.railway.app`
   - `CORS_ORIGINS` = `https://<frontend-domain>.up.railway.app`
   - `META_REDIRECT_URI` = `https://<frontend-domain>.up.railway.app/api/instagram/callback`
   - `META_WEBHOOK_VERIFY_TOKEN` = *(random string)*
   - `META_GRAPH_API_VERSION` = `v25.0`
   - `META_APP_ID` / `META_APP_SECRET` *(leave empty initially until you create your Meta App using the HTTPS URLs above, then fill and redeploy)*
4. Configure **Frontend Variables** *(important: Next.js rewrites read `BACKEND_URL` at build time, so redeploy Frontend after setting it)*:
   - `BACKEND_URL` = `https://<backend-domain>.up.railway.app`
   - `NEXT_PUBLIC_APP_NAME` = `ReplyFlow`
5. After both services show **Online**, use these URLs in Meta Developer App:
   - OAuth Redirect URI: `https://<frontend-domain>.up.railway.app/api/instagram/callback`
   - Webhook Callback URL: `https://<backend-domain>.up.railway.app/api/webhooks/instagram`
   - Privacy Policy URL: `https://<frontend-domain>.up.railway.app/privacy`
   - Terms URL: `https://<frontend-domain>.up.railway.app/terms`

---

## Heroku Deployment

Deploy backend (FastAPI + Heroku Postgres) and frontend (Next.js) as two Heroku apps (or host frontend on Vercel with `BACKEND_URL` pointing to your Heroku backend):

### Backend on Heroku
```bash
cd instagram-auto-dm/backend
heroku create replyflow-api
heroku addons:create heroku-postgresql:essential-0

# Heroku sets DATABASE_URL automatically (postgres://... is normalized to postgresql+psycopg://... by app/core/config.py)
heroku config:set \
  ENVIRONMENT=production \
  COOKIE_SECURE=true \
  SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  ENCRYPTION_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" \
  FRONTEND_URL="https://your-frontend.example.com" \
  CORS_ORIGINS="https://your-frontend.example.com" \
  META_APP_ID="YOUR_APP_ID" \
  META_APP_SECRET="YOUR_APP_SECRET" \
  META_REDIRECT_URI="https://your-frontend.example.com/api/instagram/callback" \
  META_WEBHOOK_VERIFY_TOKEN="YOUR_VERIFY_TOKEN" \
  META_GRAPH_API_VERSION="v25.0"

git subtree push --prefix instagram-auto-dm/backend heroku main
```

`backend/Procfile` automatically runs:
- `release: alembic upgrade head`
- `web: uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`

*(Tip: If deploying the frontend on a different domain from the backend, set `COOKIE_SAMESITE=none`, `COOKIE_SECURE=true`, and use Next.js `BACKEND_URL` rewrite so cookies stay first-party to the frontend domain — recommended!)*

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
