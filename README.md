# VECTRA API — Warehouse Management System Backend

**Live Backend:** https://vectra-api-1t1o.onrender.com  
**Health Endpoint:** https://vectra-api-1t1o.onrender.com/health/  
**API Documentation (Swagger):** https://vectra-api-1t1o.onrender.com/api/docs/  
**Frontend Application:** https://vectra-ui-three.vercel.app

**Backend Repository:** https://github.com/krishna-hasare13/vectra-api  
**Frontend Repository:** https://github.com/krishna-hasare13/vectra-ui

---

## 1. Project Overview

VECTRA API is the Django REST Framework backend for the VECTRA warehouse management platform. It provides transactional inventory operations, role-based access control, analytics, shuttle monitoring, and user management for the IIT Bombay Full-Stack Software Engineer assessment.

The hosted backend runs on **Neon Serverless PostgreSQL** (AWS US East 2, Ohio). The backend also supports **SQLite** for local evaluation with zero database configuration.

> **Free-Tier Cold Starts:** The Render Free Web Service suspends after inactivity. Neon Serverless PostgreSQL also suspends its compute after inactivity. The first API request after suspension may take 30–60 seconds. The health endpoint (`/health/`) can be used to verify that the backend has fully started.

---

## 2. Technology Stack

| Component | Library / Tool | Version |
|---|---|---|
| Web Framework | Django | 5.2.x |
| REST API | Django REST Framework | 3.18.x |
| Authentication | Simple JWT | 5.5.x |
| OpenAPI Schema | drf-spectacular | 0.30.x |
| Database (Production) | psycopg (v3) | 3.3.9 |
| Database (Local) | Django SQLite backend | (built-in) |
| Database URL Parsing | dj-database-url | 3.1.2 |
| WSGI Server | Gunicorn | 27.0.1 |
| Static File Serving | WhiteNoise | 6.12.0 |
| Environment Variables | python-dotenv | 1.2.4 |

---

## 3. Local Setup

### Requirements

- **Python:** 3.12 (tested and deployed)
- **pip:** bundled with Python 3.12

### Installation

```bash
cd vectra-api

# Create virtual environment
python -m venv .venv

# Activate (Linux / macOS)
source .venv/bin/activate

# Activate (Windows)
.venv\Scripts\activate

# Install pinned dependencies
pip install -r requirements.txt
```

### Environment Variables

Create a `.env` file in the `vectra-api` directory. For local evaluation, only the `EVAL_*` credential variables are required:

| Variable | Required For | Description |
|---|---|---|
| `DEBUG` | — | `True` (default) for local; `False` required in production |
| `SECRET_KEY` | Production | Cryptographic secret; hard-fails at startup if unset in production |
| `DATABASE_URL` | Production | Neon PostgreSQL connection string with `?sslmode=require` |
| `SQLITE_PATH` | Local evaluation | Path to SQLite file; defaults to `db.sqlite3` |
| `DJANGO_ALLOWED_HOSTS` | Production | Comma-separated hostnames; also auto-augmented from `RENDER_EXTERNAL_HOSTNAME` |
| `CORS_ALLOWED_ORIGINS` | Production | Comma-separated allowed origins (e.g. `https://vectra-ui-three.vercel.app`) |
| `CSRF_TRUSTED_ORIGINS` | Production | Comma-separated trusted origins for state-changing requests |
| `SECURE_SSL_REDIRECT` | Production | Leave `False` on Render; Render terminates TLS at the proxy |
| `SEED_DEMO_ON_STARTUP` | Render | `true` for initial provisioning only; must be set to `false` afterward |
| `EVAL_ADMIN_USERNAME` | Seeding & tests | Username for the Administrator evaluator account |
| `EVAL_ADMIN_PASSWORD` | Seeding & tests | Password for the Administrator evaluator account |
| `EVAL_AUDITOR_USERNAME` | Seeding & tests | Username for the Auditor evaluator account |
| `EVAL_AUDITOR_PASSWORD` | Seeding & tests | Password for the Auditor evaluator account |
| `EVAL_TECHNICIAN_USERNAME` | Seeding & tests | Username for the Technician evaluator account |
| `EVAL_TECHNICIAN_PASSWORD` | Seeding & tests | Password for the Technician evaluator account |

Environment variable loading strategy (12-Factor):
1. OS / CI variables always take precedence.
2. `.env` file values are loaded next (missing file is silently ignored).
3. Coded defaults apply last.

This means local evaluation works without creating a `.env` file, as long as `EVAL_*` variables are passed directly.

### Apply Migrations

```bash
python manage.py migrate --noinput
```

### Seed Demo Data

```bash
EVAL_ADMIN_USERNAME=admin \
EVAL_ADMIN_PASSWORD=YourAdminPassword! \
EVAL_AUDITOR_USERNAME=auditor \
EVAL_AUDITOR_PASSWORD=YourAuditorPassword! \
EVAL_TECHNICIAN_USERNAME=tech \
EVAL_TECHNICIAN_PASSWORD=YourTechPassword! \
python manage.py seed_demo
```

`seed_demo` is **deterministic and idempotent**. Running it multiple times produces the same result. It seeds:

1. All 25 warehouse grid locations (A1 transfer point, A2–E5 storage)
2. The three RBAC role groups (`Admin`, `Auditor`, `Technician`)
3. Three evaluator user accounts (one per role)
4. Shuttle unit `SH-001` in IDLE state at 87% battery
5. 12 active pallets and synthetic 7-day movement history

If a user already exists with an identical password, the password and token version are left unchanged. If the password has changed, the account is updated and the `token_version` is incremented to invalidate any previously issued tokens.

### Run Development Server

```bash
python manage.py runserver 127.0.0.1:8000
```

---

## 4. Database Configuration

### Local Evaluation: SQLite

When `DATABASE_URL` is not set and `DEBUG=True`, Django uses SQLite. The file path is controlled by:

```
SQLITE_PATH=path/to/db.sqlite3   (relative to vectra-api/ or absolute)
```

If `SQLITE_PATH` is not set, the database defaults to `vectra-api/db.sqlite3`.

This requires zero external database setup and is compatible with the standard assessment evaluator workflow.

### Production: Neon PostgreSQL

When `DATABASE_URL` is set, `dj-database-url` configures PostgreSQL with:
- SSL required (`ssl_require=True`)
- Connection health checks enabled
- Maximum connection age: 600 seconds

When `DEBUG=False` and `DATABASE_URL` is not set, Django raises a `RuntimeError` at startup to prevent accidental use of ephemeral SQLite in production.

---

## 5. API Endpoint Reference

### Authentication

| Method | Endpoint | Auth | Roles | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/auth/login/` | None | Any | Authenticate and receive access + refresh tokens |
| `POST` | `/api/v1/auth/refresh/` | None | Any | Rotate refresh token, return new access token |
| `POST` | `/api/v1/auth/logout/` | Bearer | Any | Blacklist the refresh token |
| `GET` | `/api/v1/auth/me/` | Bearer | Any | Current user identity and role |

### Warehouse

| Method | Endpoint | Auth | Roles | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/warehouse/locations/` | Bearer | All | 25 grid positions with nested pallet summaries |
| `POST` | `/api/v1/warehouse/load/` | Bearer | Admin, Technician | Load pallet into a storage location |
| `POST` | `/api/v1/warehouse/unload/` | Bearer | Admin, Technician | Unload pallet from a storage location |
| `GET` | `/api/v1/warehouse/pallets/` | Bearer | All | Active pallet inventory |

### Analytics

| Method | Endpoint | Auth | Roles | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/analytics/summary/` | Bearer | Admin, Auditor | Current capacity, occupied, free, and occupancy percentage |
| `GET` | `/api/v1/analytics/history/` | Bearer | Admin, Auditor | 7 calendar days of occupancy data (Asia/Kolkata) |

### Shuttle

| Method | Endpoint | Auth | Roles | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/shuttle/` | Bearer | All | Shuttle SH-001 operational state and battery level |

### User Management

| Method | Endpoint | Auth | Roles | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/users/` | Bearer | Admin | List all application users |
| `POST` | `/api/v1/users/` | Bearer | Admin | Create Auditor or Technician account |
| `PATCH` | `/api/v1/users/{id}/` | Bearer | Admin | Update role or active status |
| `POST` | `/api/v1/users/{id}/reset-password/` | Bearer | Admin | Reset password and invalidate existing tokens |

### Infrastructure

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/health/` | None | Liveness and database connectivity probe |
| `GET` | `/api/docs/` | None | Swagger UI |
| `GET` | `/api/redoc/` | None | ReDoc UI |
| `GET` | `/api/schema/` | None | OpenAPI 3.0.3 JSON schema |

---

## 6. Role-Based Access Control

RBAC is enforced server-side using Django's built-in `User` and `Group` models. Three groups are created by `seed_demo`:

| Group | Constant | Access Level |
|---|---|---|
| `Admin` | `ROLE_ADMIN` | Full access to all endpoints |
| `Auditor` | `ROLE_AUDITOR` | Read access to warehouse, analytics, and shuttle; no mutations |
| `Technician` | `ROLE_TECHNICIAN` | Read warehouse, shuttle; load and unload pallets; no analytics, no user management |

**Enforcement:** Every authenticated endpoint passes through a custom DRF permission class that reads the user's group membership at request time. A user must belong to exactly one recognized role group. Users with no recognized role or with multiple recognized roles are rejected with HTTP 403.

Administrators cannot create other Administrator accounts through the API. Only Auditor and Technician accounts can be provisioned.

Administrators cannot deactivate their own account to prevent self-lockout.

---

## 7. Authentication & Token Invalidation

### Token Configuration (from `settings.py`)

| Setting | Value |
|---|---|
| Access token lifetime | 15 minutes |
| Refresh token lifetime | 7 days |
| Refresh token rotation | Enabled |
| Blacklisting after rotation | Enabled |

### Token Versioning

VECTRA uses `VersionedJWTAuthentication`, a custom subclass of Simple JWT. Every issued access token carries a `token_version` claim. On each authenticated request, the backend compares this claim to the user's current `token_version` stored in `UserAuthState`.

**Events that increment `token_version` (immediately rejecting all previously issued tokens):**

- Administrator resets a user's password (`POST /api/v1/users/{id}/reset-password/`)
- Account is reactivated after deactivation

This provides a mechanism to invalidate active sessions without waiting for token expiry.

**Important:** Blacklisting a refresh token prevents new access tokens from being issued, but does not revoke access tokens that have already been issued. Those remain valid until their 15-minute window expires. `token_version` checking addresses this for password-change and account-state events.

---

## 8. Pallet Transaction Integrity

Load and unload operations execute within `transaction.atomic()` blocks with `select_for_update()` row locking on `StorageLocation`. This prevents two concurrent requests from both successfully loading a pallet into the same slot on PostgreSQL.

**Stale-unload protection:** The unload request must supply the `pallet_id` currently registered at that location. If the location has changed between when the client read the state and when the unload request arrives, the backend returns HTTP 409 Conflict.

**SQLite concurrency note:** `select_for_update()` is a no-op on SQLite. Database unique constraints still prevent double-occupancy, but concurrent write-modify-write races are possible under high load. Under SQLite, transient lock contention may produce HTTP 503 with `Retry-After: 1`. Clients are expected to retry after the indicated delay; the backend does not retry automatically.

---

## 9. Analytics and Data Boundaries

### Summary Endpoint

Returns the current count of storage locations with active pallets, excluding the A1 transfer point. Total capacity is always 24 (positions A2 through E5).

```
total_capacity = count of non-transfer-point storage locations = 24
occupied_count = count of active pallets (unloaded_at IS NULL) in non-transfer-point locations
free_count = total_capacity - occupied_count
occupancy_percentage = (occupied_count / total_capacity) × 100
```

### History Endpoint

Returns 7 calendar days of occupancy history ending today in the Asia/Kolkata timezone. For each completed day, occupancy is the inventory state at end-of-day (midnight Asia/Kolkata). For today, occupancy matches the current summary.

For the hosted instance, this history is populated by the synthetic data seeded by `seed_demo`. The data illustrates the chart and does not represent real warehouse throughput.

---

## 10. Shuttle Telemetry

The shuttle endpoint returns the operational state and battery level of `SH-001` as stored in the `Shuttle` database table. The initial state is seeded by `seed_demo` as `IDLE` with 87% battery. This is simulated state maintained in the database; it does not connect to real hardware.

---

## 11. Static Files & Production Stack

### WhiteNoise

WhiteNoise serves static assets directly from the Django process using `CompressedStaticFilesStorage`. This includes Swagger UI CSS and JavaScript, Django Admin assets, and the DRF browsable API styles. No external object storage is required.

`python manage.py collectstatic --noinput` is run automatically by `bin/render-start.sh` before Gunicorn starts.

### Gunicorn

```bash
gunicorn config.wsgi:application \
  --bind 0.0.0.0:${PORT:-8000} \
  --workers 2 \
  --timeout 120
```

`PORT` is provided automatically by Render's runtime environment.

### Render Startup Script

`bin/render-start.sh` executes on every Render deployment in this order:

1. `python manage.py migrate --noinput` — apply pending migrations
2. `python manage.py collectstatic --noinput` — collect static assets for WhiteNoise
3. If `SEED_DEMO_ON_STARTUP=true`, run `python manage.py seed_demo` — idempotent demo seeding
4. `exec gunicorn ...` — start the production server

### SEED_DEMO_ON_STARTUP Lifecycle

Set `SEED_DEMO_ON_STARTUP=true` for the **initial deployment** to provision the database with demo users, grid locations, shuttle, and synthetic inventory.

After the initial deployment has completed successfully, **set `SEED_DEMO_ON_STARTUP=false`** (or remove the variable) in Render's environment variables dashboard. This prevents the seed routine from running on every subsequent restart or redeployment.

`seed_demo` is idempotent and will not duplicate data, but running it unnecessarily on every cold start wastes startup time and can be a source of confusion during debugging.

---

## 12. SQLite Concurrency & Local Evaluation

SQLite uses file-level locking. Under concurrent write transactions, Django may raise `sqlite3.OperationalError: database is locked`. The load and unload views catch `OperationalError` during `TransientLockError` conditions and return:

```
HTTP 503 Service Unavailable
Retry-After: 1
{"detail": "..."}
```

Clients are expected to wait and retry manually after receiving 503. The backend does not perform automatic client-side retries.

For evaluation scenarios involving a single user, database lock contention on SQLite is effectively zero.

---

## 13. Test Results

### Automated Regression Tests (Local SQLite)

The following results were recorded during the Phase 8A regression run against an isolated local SQLite database:

| Suite | Result |
|---|---|
| Django backend (`python manage.py test`) | 112 / 112 passed |
| Playwright end-to-end (Chromium headless) | 22 / 22 passed |
| TypeScript strict compiler | 0 errors |
| ESLint | 0 errors, 0 warnings |
| OpenAPI schema validation | 0 errors, 0 warnings |
| Production Vite build | Passed |

The full backend test suite was executed against SQLite, not against the hosted PostgreSQL database.

### Hosted Manual Testing

After deployment to Render and Neon PostgreSQL, the project owner manually verified the application across all three roles at the production URL:

- Administrator login, dashboard, warehouse load/unload, inventory, analytics, user management
- Auditor login, read-only warehouse view, analytics, blocked mutations
- Technician login, operational warehouse operations, blocked analytics and user management

---

## 14. Security Notes

- `SECRET_KEY` is never committed. The development-only placeholder key causes a startup `RuntimeError` when `DEBUG=False`.
- `ALLOWED_HOSTS` defaults to `["localhost", "127.0.0.1"]` and is extended from `DJANGO_ALLOWED_HOSTS` and `RENDER_EXTERNAL_HOSTNAME` automatically.
- `CORS_ALLOWED_ORIGINS` defaults to localhost in `DEBUG=True`. In production, it must be explicitly set to the Vercel frontend origin.
- Passwords are stored using Django's default PBKDF2-SHA256 password hasher.
- Refresh tokens are blacklisted on logout and rotated on every refresh. Stale refresh tokens cannot generate new access tokens.
- `SECURE_SSL_REDIRECT=False` is intentional on Render; Render terminates TLS at the proxy edge and forwards HTTP internally.

---

## 15. Supporting Documentation

- [Frontend README](https://github.com/krishna-hasare13/vectra-ui#readme) — React frontend setup, Playwright testing, evaluator compatibility
- [AI_USAGE.md](https://github.com/krishna-hasare13/vectra-ui/blob/main/AI_USAGE.md) — Transparent disclosure of AI assistance and human contributions
- [DESIGN.md](https://github.com/krishna-hasare13/vectra-ui/blob/main/DESIGN.md) — Design system specification and architecture decisions
