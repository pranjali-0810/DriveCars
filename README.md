# DriveEasy Rentals

## Setup (Python 3.11+, Node 18+, PostgreSQL 14+)
```
createdb driveeasy && createdb driveeasy_test
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                # edit values
alembic upgrade head
SEED_PASSWORD='choose-one' python seed.py           # admin@, staff@, customer@example.com
uvicorn app.main:app --reload                       # API docs: /docs
pytest                                              # uses TEST_DATABASE_URL
# new terminal
cd frontend && npm install && npm run dev
```
PowerShell: `$env:SEED_PASSWORD='choose-one'; python seed.py`

## Architecture
```mermaid
flowchart LR
 UI[React] -->|HTTP JSON| API[main.py: auth, validation, routes] --> S[services.py: rules] --> D[(PostgreSQL)]
 API --> D
```
Modular monolith. Rules live in services.py; simple CRUD goes from routes to the ORM.

## ER diagram
```mermaid
erDiagram
 users ||--o{ reservations : makes
 categories ||--o{ cars : groups
 cars ||--o{ reservations : has
 cars ||--o{ maintenance : has
 users { int id PK
  string email UK
  string phone UK
  string password_hash
  string role }
 categories { int id PK
  string name UK }
 cars { int id PK
  string registration UK
  int category_id FK
  decimal daily_rate
  string status }
 reservations { int id PK
  int user_id FK
  int car_id FK
  date start_date
  date end_date
  decimal daily_rate
  decimal total
  string status }
 maintenance { int id PK
  int car_id FK
  date start_date
  date end_date }
```
Double booking: a car row lock serialises requests, and a PostgreSQL exclusion constraint rejects overlapping active reservations.

## API
Errors are `{"error":{"code","message"}}` (401, 403, 404, 409, 422, 500). Request and response shapes: `/docs`.

| Method and path | Access | Purpose / errors |
|---|---|---|
| POST /auth/register, /auth/login | public | account, token; 401, 409, 422 |
| GET /auth/me | signed in | profile; 401 |
| GET /categories, /cars | public | list, search; 422 |
| POST /categories, /cars | admin | create; 401, 403, 409, 422 |
| PATCH /cars/{id} | admin; staff status only | 403, 404, 409 |
| GET /maintenance | staff, admin | list; 403 |
| POST /maintenance | admin | 404, 409, 422 |
| POST /reservations | customer | 404, 409, 422 |
| GET /reservations, /reservations/{id} | owner, staff, admin | 401, 404 |
| POST /reservations/{id}/cancel | owner, admin | 404, 409 |
| POST /fines | staff, admin | issue a fine on a started, active rental; 403, 404, 409, 422 |
| GET /fines | customer (own), staff, admin | optional `status` filter |
| PATCH /fines/{id} | staff, admin (waive: admin only) | mark paid or waived; 403, 404, 409 |

## Assumptions (get mentor approval)
Rental period is [start, end). Cancellation closes on the start date. Server's local date is "today". Staff can view bookings and change car status only. Rates are per car. Payments are omitted (optional); a fine is marked paid by staff, with no online payment. Fines can be issued only on active reservations whose start date has arrived, and a settled fine cannot be changed.

## Known limitations
No token revocation or login rate limit. Maintenance and categories cannot be edited or deleted. Out-of-service does not cancel existing bookings. Search speed is not yet measured.

## Manual UI checklist
Register, sign in, search with dates, book, see the booking, cancel. Try an overlap and reversed dates. As admin, add maintenance and change a rate; confirm the old total is unchanged. Stop the API and check the error message.
