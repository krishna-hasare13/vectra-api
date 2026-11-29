# VECTRA — Enterprise Warehouse Management API

Backend REST API for **VECTRA**, an enterprise-grade warehouse management system built for the IIT Bombay Full-Stack Software Engineer assessment.

---

## 1. Supported Python Version & Frontend Reference

- **Python 3.12+** (tested and verified on Python 3.12.0)
- **Django 5.2** & **Django REST Framework 3.15+**
- **Frontend Client Repository:** [vectra-ui](https://github.com/krishna-hasare13/vectra-ui)

---

## 2. Installation & Setup

```bash
# Navigate to the backend directory
cd vectra-api

# Create and activate virtual environment
python -m venv .venv

# On Windows (PowerShell):
.venv\Scripts\Activate.ps1

# On Linux / macOS:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

---

## 3. Environment Variable Configuration

Create a `.env` file in `vectra-api/` or pass variables via your environment:

| Variable | Description | Default |
|---|---|---|
| `SECRET_KEY` | Django secret key (required in production; fallback in DEBUG) | Insecure dev fallback |
| `DEBUG` | Enable/disable debug mode (`True` / `False`) | `True` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated permitted host headers | `localhost,127.0.0.1` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated allowed frontend origins | `http://localhost:5173` |
| `SQLITE_PATH` | File path for SQLite database | `db.sqlite3` |
| `EVAL_ADMIN_USERNAME` | Evaluator Admin username (for `seed_demo`) | Required for seeding |
| `EVAL_ADMIN_PASSWORD` | Evaluator Admin password (for `seed_demo`) | Required for seeding |
| `EVAL_AUDITOR_USERNAME` | Evaluator Auditor username (for `seed_demo`) | Required for seeding |
| `EVAL_AUDITOR_PASSWORD` | Evaluator Auditor password (for `seed_demo`) | Required for seeding |
| `EVAL_TECHNICIAN_USERNAME` | Evaluator Technician username (for `seed_demo`) | Required for seeding |
| `EVAL_TECHNICIAN_PASSWORD` | Evaluator Technician password (for `seed_demo`) | Required for seeding |

---

## 4. Database Migrations

Apply database schema migrations:

```bash
python manage.py migrate --noinput
```

---

## 5. Demo Seeding Command

Seed warehouse grid, evaluator roles, shuttle, and 7-day inventory history:

```bash
python manage.py seed_demo
```

### Seed Idempotency Behavior
- **Grid Locations**: Verifies all 25 grid positions (A1 transfer point, and remaining 24 permanent storage locations across columns A–E and rows 1–5). Detects corrupted or inconsistent coordinates and fails safely without overwriting.
- **Evaluator Accounts**: Validates that all six `EVAL_*` variables are set and usernames are distinct. If an account already exists with the same credentials, password hashes and active sessions are preserved. If credentials changed, the password is updated and previous sessions are invalidated via token versioning.
- **Warehouse Shuttle**: Ensures `SH-001` exists (initial: IDLE, 87% battery). Subsequent seed executions preserve live operational status and battery level.
- **Synthetic Inventory**: Checks a deterministic seed marker (`PLT-DEMO-`). If already seeded, skips inventory creation without duplicating records or refilling slots that technicians legitimately unloaded.

---

## 6. Running the Local Server

```bash
python manage.py runserver 8000
```

Readiness endpoint:
- `GET http://localhost:8000/health/` (unauthenticated, returns `{"status": "ok"}`)

---

## 7. Automated Test Execution

Run the complete 112-test automated suite across all applications:

```bash
python manage.py test
```

Generate and validate OpenAPI documentation schema:

```bash
python manage.py spectacular --file schema.yaml --validate
```

---

## 8. API Documentation Locations

When running locally (`http://localhost:8000`):
- **Swagger UI**: `/api/docs/`
- **ReDoc Interactive Documentation**: `/api/redoc/`
- **OpenAPI Schema (JSON)**: `/api/schema/`

---

## 9. Analytics & Daily Occupancy Definition

- **Capacity**: Total storage capacity is **24 slots** (positions A2–E5 and B1–E1; 24 permanent storage slots across columns A–E and rows 1–5). Transfer point **A1** is strictly excluded from capacity, occupied, and free counts.
- **Timezone**: All daily boundaries are computed in **`Asia/Kolkata`**.
- **Historical Occupancy**: For completed calendar days, occupancy represents the snapshot at the end of that day (next midnight boundary `00:00:00` in `Asia/Kolkata`), derived from pallet load and unload lifecycle records.
- **Today's Occupancy**: For the current day, occupancy represents live active inventory and strictly equals `/api/v1/analytics/summary/`.

---

## 10. Authentication & Session Invalidation Behavior

- **RBAC**: Three centralized roles (`Admin`, `Auditor`, `Technician`). Every user must belong to exactly one recognized role.
- **Session Versioning (`UserAuthState`)**: Each user has a `token_version` claim embedded in access and refresh tokens.
- **Deactivation**: Deactivating a user preserves their password while blacklisting outstanding refresh tokens and incrementing `token_version`. Pre-deactivation access tokens cannot regain access even after account reactivation. Upon reactivation, the user logs in normally with their original password.
- **Password Reset**: Incrementing `token_version` invalidates all previous sessions and active tokens immediately.

---

## 11. SQLite Concurrency & Local Evaluator

SQLite operates with file-level database locking during write transactions. Under high concurrent write loads (e.g. parallel load/unload requests), database lock contention may raise transient SQLite errors (`sqlite3.OperationalError: database is locked`).

To handle this cleanly:
- Load and unload operations catch transient locking errors and return **`HTTP 503 Service Unavailable`** with a **`Retry-After: 1`** header.
- Clients can retry using standard bounded exponential backoff.
- Local assessment evaluations and tests continue to run reliably on SQLite using `SQLITE_PATH`.

---

## 12. Production Deployment (Render + Neon PostgreSQL)

VECTRA backend is designed for 100% free-tier HTTPS hosting on **Render** (Free Web Service) backed by a managed **Neon** (Free Serverless PostgreSQL) database.

### 12.1 Database Strategy: PostgreSQL via DATABASE_URL
- When `DATABASE_URL` is configured, Django automatically connects to PostgreSQL via `dj-database-url` and `psycopg` (v3).
- SSL encryption is strictly enforced (`ssl_require=True` / `sslmode=require`), matching Neon's security requirements.
- Connection pooling and health checks are enabled (`conn_health_checks=True`, `conn_max_age=600`).
- When `DEBUG=False`, Django will **fail fast** at startup if `DATABASE_URL` is omitted, preventing accidental writes to Render's ephemeral disk.

### 12.2 Production WSGI & Static Files (WhiteNoise)
- **WSGI Server:** Gunicorn 27+ with 2 worker processes:
  ```bash
  gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120
  ```
- **Static Assets:** Handled directly in-process via WhiteNoise (`CompressedStaticFilesStorage`). Admin and OpenAPI Swagger / ReDoc UI assets load over HTTPS without external object storage.

### 12.3 Startup Script (`bin/render-start.sh`)
The automated Linux startup script executes on every Render deployment:
1. Applies pending migrations: `python manage.py migrate --noinput`
2. Collects static assets: `python manage.py collectstatic --noinput`
3. Optionally seeds idempotent demo data if `SEED_DEMO_ON_STARTUP=true` is set.
4. Starts Gunicorn on Render's assigned dynamic port `$PORT`.

> **Important Operational Lifecycle Notice for `SEED_DEMO_ON_STARTUP`:**
> `SEED_DEMO_ON_STARTUP=true` is intended **strictly for the initial database provisioning**. Once the first deployment completes and the demo users/inventory are seeded successfully, **set `SEED_DEMO_ON_STARTUP=false`** (or remove the variable) in the Render environment variables dashboard. Disabling it prevents re-running the demo seeding routine on subsequent service restarts, code redeployments, or free-tier cold-start wakeups.

### 12.4 Render Environment Variables Reference

| Variable | Recommended Value / Description | Notes |
|---|---|---|
| `PYTHON_VERSION` | `3.12.0` | Matches tested local environment |
| `DEBUG` | `False` | Disables debug mode and enforces security checks |
| `SECRET_KEY` | *(Render auto-generated 64-char key)* | Cryptographically secure production secret (variable name is `SECRET_KEY`) |
| `DATABASE_URL` | `postgresql://user:pass@ep-xyz.region.aws.neon.tech/neondb?sslmode=require` | From Neon Console (SSL required) |
| `DJANGO_ALLOWED_HOSTS` | `vectra-api.onrender.com,localhost,127.0.0.1` | Must match your exact assigned Render hostname. Also auto-augmented via Render's `RENDER_EXTERNAL_HOSTNAME`. |
| `CORS_ALLOWED_ORIGINS` | `https://vectra-ui.vercel.app` | Your Vercel frontend URL (no trailing slash) |
| `CSRF_TRUSTED_ORIGINS` | `https://vectra-ui.vercel.app,https://vectra-api.onrender.com` | Trusted origins for state mutations |
| `SEED_DEMO_ON_STARTUP` | `true` (initial) / `false` (post-initial) | Enable for initial run; disable after database is seeded |
| `EVAL_ADMIN_USERNAME` | `demo_admin` | Disposable hosted admin username |
| `EVAL_ADMIN_PASSWORD` | *(Secure generated password)* | Generated via `scripts/generate_hosted_credentials.py` |
| `EVAL_AUDITOR_USERNAME` | `demo_auditor` | Disposable hosted auditor username |
| `EVAL_AUDITOR_PASSWORD` | *(Secure generated password)* | Generated via `scripts/generate_hosted_credentials.py` |
| `EVAL_TECHNICIAN_USERNAME` | `demo_technician` | Disposable hosted technician username |
| `EVAL_TECHNICIAN_PASSWORD` | *(Secure generated password)* | Generated via `scripts/generate_hosted_credentials.py` |
| `SECURE_SSL_REDIRECT` | `False` | Render terminates TLS at the proxy boundary |
