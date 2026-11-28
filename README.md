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

## 11. SQLite Concurrency Limitations

SQLite operates with file-level database locking during write transactions. Under high concurrent write loads (e.g. parallel load/unload requests), database lock contention may raise transient SQLite errors (`sqlite3.OperationalError: database is locked`).

To handle this cleanly:
- Load and unload operations catch transient locking errors and return **`HTTP 503 Service Unavailable`** with a **`Retry-After: 1`** header.
- Clients can retry using standard bounded exponential backoff.
