# DriveEasy Rentals

A full-stack car rental platform built with React (Vite), FastAPI, SQLAlchemy, Alembic, and PostgreSQL using a three-tier modular monolith architecture.

## Prerequisites & Setup (Clean Checkout)
Requires **Python 3.11+**, **Node.js 18+**, and **PostgreSQL 14+**.

### 1. Create Databases
```bash
createdb driveeasy
createdb driveeasy_test
```

### 2. Configure & Start Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

cp .env.example .env             # Windows: copy .env.example .env
# Edit .env with your PostgreSQL credentials and a 32+ char JWT_SECRET

alembic upgrade head
SEED_PASSWORD='ChangeMe123!' python seed.py   # PowerShell: $env:SEED_PASSWORD='ChangeMe123!'; python seed.py
uvicorn app.main:app --reload                 # API runs on http://127.0.0.1:8000 (Swagger UI: /docs)
```

### 3. Start Frontend (New Terminal)
```bash
cd frontend
npm install
npm run dev                      # UI runs on http://localhost:5173
```

### 4. Run Automated Tests
```bash
cd backend
pytest -v
```
*(Runs unit, integration, boundary, role, and concurrency tests against `TEST_DATABASE_URL` by applying and tearing down Alembic migrations automatically.)*

---

## Configuration & Environment Plan
Secrets are excluded from Git via `.gitignore` and documented in `backend/.env.example`:
- `DATABASE_URL`: Primary PostgreSQL connection string (`postgresql+psycopg://...`).
- `TEST_DATABASE_URL`: Isolated PostgreSQL database used exclusively by `pytest`.
- `JWT_SECRET`: Symmetric signing secret (enforced `>= 32` characters at startup) for HS256 JWTs (2-hour expiry).
- `FRONTEND_ORIGIN`: Strict CORS origin allowlist (default `http://localhost:5173`).

---

## Three-Tier Architecture & Module Boundaries
```mermaid
flowchart LR
  UI["Presentation Tier<br/>React + Vite (frontend/src/main.jsx)"] -->|HTTP / JSON + Bearer JWT| API["API Layer<br/>FastAPI (backend/app/main.py)"]
  API --> SVC["Business Logic Tier<br/>Domain Rules (backend/app/services.py)"]
  SVC --> ORM["Data Tier<br/>SQLAlchemy + Alembic (models.py, db.py)"]
  API --> ORM
  ORM --> DB[(PostgreSQL)]
```

- **Presentation Tier (`frontend/`):** Renders role-aware views, client form inputs, loading/empty states, and structured API error messages. Never trusted as the sole enforcer of rules.
- **Application / Business Logic Tier (`backend/app/main.py` & `services.py`):** `main.py` handles HTTP routing, Pydantic validation, JWT authentication, and RBAC dependencies. `services.py` contains pure domain rules (date validation, overlap math, pricing snapshots, cancellation rules, locking) with zero HTTP imports so logic can be unit-tested directly.
- **Data Tier (`backend/app/models.py`, `db.py`, `alembic/`):** Defines relational tables, foreign keys, unique constraints, and versioned schema migrations.

---

## Relational ER Diagram & Concurrency Control
```mermaid
erDiagram
  users ||--o{ reservations : makes
  categories ||--o{ cars : groups
  cars ||--o{ reservations : has
  cars ||--o{ maintenance : has

  users {
    int id PK
    string name
    string email UK
    string phone UK
    string password_hash
    string role
  }
  categories {
    int id PK
    string name UK
  }
  cars {
    int id PK
    string registration UK
    int category_id FK
    decimal daily_rate
    string status
  }
  reservations {
    int id PK
    int user_id FK
    int car_id FK
    date start_date
    date end_date
    decimal daily_rate
    decimal total
    string status
  }
  maintenance {
    int id PK
    int car_id FK
    date start_date
    date end_date
    string note
  }
```

### Key Integrity & Concurrency Safeguards
- **Date-Range Convention (`[start_date, end_date)`):** Start-inclusive, end-exclusive (`a_start < b_end and b_start < a_end`). A booking ending on May 5 allows a new booking starting on May 5.
- **Double-Booking Prevention:** `services.lock_car()` acquires a row-level pessimistic lock (`SELECT ... FOR UPDATE`) on the target `cars` row inside the transaction before checking active reservation or maintenance overlaps, backed by a database-level PostgreSQL exclusion constraint.
- **Price Snapshot:** `reservations` stores `daily_rate` and `total` at booking time so later fleet rate edits never alter historical bookings.
- **Identity & Data Protection:** `email` and `phone` are unique; passwords are hashed with `bcrypt` and `password_hash` is excluded from all Pydantic response schemas.

---

## REST API Contract
All errors follow `{"error": {"code": "<string>", "message": "<string>"}}`. Interactive OpenAPI docs are available at `/docs`.

| Method & Path | Auth / Role | Request Body / Query | Success Response | Error Codes |
|---|---|---|---|---|
| `POST /auth/register` | Public | `{name, email, phone, password}` | `201` `{id, name, email, phone, role}` | `409` duplicate, `422` validation |
| `POST /auth/login` | Public | `{email, password}` | `200` `{token, role}` | `401` bad credentials, `422` |
| `GET /auth/me` | Any signed-in | — | `200` `{id, name, email, phone, role}` | `401` unauthenticated |
| `GET /categories` | Public | — | `200` `[{id, name}]` | — |
| `POST /categories` | `admin` | `{name}` | `201` `{id, name}` | `401`, `403`, `409`, `422` |
| `GET /cars` | Public | `?start_date&end_date&category_id&max_price&limit&offset` | `200` `[{id, registration, model, category_id, daily_rate, status}]` | `422` partial/past/reversed dates |
| `POST /cars` | `admin` | `{registration, model, category_id, daily_rate, status}` | `201` `CarOut` | `401`, `403`, `409`, `422` |
| `PATCH /cars/{car_id}` | `admin` (all), `staff` (`status` only) | `{daily_rate?, category_id?, status?}` | `200` `CarOut` | `401`, `403`, `404`, `409`, `422` |
| `GET /maintenance` | `staff`, `admin` | `?limit&offset` | `200` `[{id, car_id, start_date, end_date, note}]` | `401`, `403` |
| `POST /maintenance` | `admin` | `{car_id, start_date, end_date, note}` | `201` `MaintOut` | `401`, `403`, `404`, `409` conflict, `422` |
| `POST /reservations` | `customer` | `{car_id, start_date, end_date}` | `201` `{id, user_id, car_id, start_date, end_date, daily_rate, total, status}` | `401`, `403`, `404`, `409` unavailable, `422` |
| `GET /reservations` | `customer` (own), `staff`/`admin` (all) | `?upcoming=bool&limit&offset` | `200` `[ResOut]` | `401` |
| `GET /reservations/{rid}` | Owner, `staff`, `admin` | — | `200` `ResOut` | `401`, `404` |
| `POST /reservations/{rid}/cancel` | Owner, `admin` | — | `200` `ResOut` (`status="cancelled"`) | `401`, `403`, `404`, `409` not cancellable |

---

## Major Design Decisions & Assumptions
1. **Modular Monolith over Microservices:** Keeps transactional row-locking (`cars` -> `reservations`/`maintenance`) in a single ACID PostgreSQL transaction without distributed locking overhead.
2. **Half-Open Date Intervals `[start, end)`:** Matches standard hotel/rental turnover semantics and prevents false conflicts on back-to-back bookings.
3. **Cancellation Cutoff:** Allowed while `status == "active"` and `today < start_date` (using server local date); cancelled reservations immediately free availability.
4. **Staff Scope:** Staff can inspect all reservations and update vehicle operational `status`, while pricing, car creation, and maintenance scheduling remain `admin`-only.
5. **Payments Out of Scope:** Per project brief, no payment gateway is integrated.

## Known Limitations
- JWTs are stateless with a 2-hour expiry and no server-side token revocation blocklist.
- Login endpoint does not enforce IP-based rate limiting.
- Maintenance windows and categories support creation and listing, without edit/delete endpoints.
- Marking a car `out_of_service` blocks new bookings immediately, but does not auto-cancel pre-existing future bookings.
- Local car-search latency (`< 200 ms` target) is bounded via pagination (`limit <= 100`) and indexed foreign keys, though formal load benchmarks are not included.

## Manual End-to-End UI Verification Checklist
1. Register a new customer account and sign in; verify invalid login shows an error message.
2. Search cars with valid future dates, category, and max price filters; verify unavailable cars are excluded.
3. Book an available car and confirm total price equals `daily_rate * days`.
4. Attempt a second booking on overlapping dates (expect conflict error) and back-to-back starting on the previous `end_date` (expect success).
5. Sign in as `admin`, schedule maintenance on a car, and verify customer searches exclude it during those dates.
6. As `admin`, update a car's `daily_rate`, then verify the existing customer reservation retains its original `daily_rate` and `total`.
7. Cancel an active future reservation as the owning customer and verify the dates become bookable again.
8. Stop the backend server and verify the UI displays a clear connection/API failure message.