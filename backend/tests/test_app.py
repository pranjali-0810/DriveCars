from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from app import services as s
from app.db import Session
from app.main import app
from app.models import User

api = TestClient(app)
D = lambda n: str(date.today() + timedelta(days=n))

@pytest.fixture(autouse=True)
def schema():
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head"); yield; command.downgrade(cfg, "base")

def user(n, role="customer"):
    body = {"name": "U", "email": f"u{n}@example.com", "phone": f"900000000{n}", "password": "password123"}
    r = api.post("/auth/register", json=body); assert r.status_code == 201
    assert "password_hash" not in r.json()
    if role != "customer":
        with Session.begin() as db: db.get(User, r.json()["id"]).role = role
    token = api.post("/auth/login", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}

@pytest.fixture
def world():
    a, c = user(1, "admin"), user(2)
    cat = api.post("/categories", json={"name": "SUV"}, headers=a).json()["id"]
    car = api.post("/cars", json={"registration": "AB123", "model": "X", "category_id": cat, "daily_rate": "100"}, headers=a).json()["id"]
    return a, c, car, cat

def book(h, car, a, b):
    return api.post("/reservations", json={"car_id": car, "start_date": D(a), "end_date": D(b)}, headers=h)

def test_unit_rules():
    y = date(2026, 12, 31)
    assert s.total_price(Decimal("10"), y, date(2027, 1, 2)) == 20
    assert not s.overlaps(1, 3, 3, 5) and s.overlaps(1, 4, 3, 5)
    assert s.can_cancel("active", y, date(2026, 12, 30)) and not s.can_cancel("active", y, y)
    assert not s.can_cancel("cancelled", y, date(2026, 12, 30))

def test_booking_flow(world):
    a, c, car, _ = world
    r = book(c, car, 2, 5); assert r.status_code == 201
    rid = r.json()["id"]
    assert book(c, car, 4, 6).status_code == 409
    assert book(c, car, 5, 7).status_code == 201          # back to back [start, end)
    api.patch(f"/cars/{car}", json={"daily_rate": "999"}, headers=a)
    assert Decimal(api.get(f"/reservations/{rid}", headers=c).json()["total"]) == 300
    other = user(3)
    assert api.get(f"/reservations/{rid}", headers=other).status_code == 404
    assert api.post(f"/reservations/{rid}/cancel", headers=other).status_code == 404
    assert api.post(f"/reservations/{rid}/cancel", headers=c).status_code == 200
    assert api.post(f"/reservations/{rid}/cancel", headers=c).status_code == 409  # already cancelled
    assert book(other, car, 2, 5).status_code == 201      # freed

@pytest.mark.parametrize("a,b", [(3, 3), (5, 3), (-1, 2)])
def test_bad_dates(world, a, b):
    assert book(world[1], world[2], a, b).status_code == 422

def test_maintenance_and_roles(world):
    a, c, car, cat = world
    st = user(4, "staff")
    body = {"car_id": car, "start_date": D(3), "end_date": D(5)}
    assert api.post("/maintenance", json=body, headers=c).status_code == 403
    assert api.post("/maintenance", json=body, headers=st).status_code == 403
    assert api.post("/maintenance", json=body, headers=a).status_code == 201
    assert api.post("/maintenance", json=body, headers=a).status_code == 409  # duplicate maintenance
    assert book(c, car, 4, 8).status_code == 409
    assert api.get("/cars", params={"start_date": D(4), "end_date": D(6)}).json() == []

    # Staff permissions: can view maintenance/reservations & update status, cannot change rate
    assert api.get("/maintenance", headers=st).status_code == 200
    assert api.patch(f"/cars/{car}", json={"daily_rate": "50"}, headers=st).status_code == 403
    assert api.patch(f"/cars/{car}", json={"status": "out_of_service"}, headers=st).status_code == 200
    assert book(c, car, 10, 12).status_code == 409          # out_of_service blocks booking

    # Maintenance blocked when active booking already exists
    assert api.patch(f"/cars/{car}", json={"status": "available"}, headers=st).status_code == 200
    assert book(c, car, 10, 12).status_code == 201
    assert api.post("/maintenance", json={"car_id": car, "start_date": D(11), "end_date": D(13)}, headers=a).status_code == 409
    assert len(api.get("/reservations", headers=st).json()) == 1

def test_search_filters(world):
    a, _, car1, cat1 = world
    cat2 = api.post("/categories", json={"name": "Sedan"}, headers=a).json()["id"]
    api.post("/cars", json={"registration": "CD456", "model": "Y", "category_id": cat2, "daily_rate": "250"}, headers=a)
    assert len(api.get("/cars", params={"category_id": cat1}).json()) == 1
    assert len(api.get("/cars", params={"max_price": "150"}).json()) == 1
    assert api.get("/cars", params={"start_date": D(2)}).status_code == 422

def test_bad_input_and_duplicates(world):
    body = {"name": "U", "email": "u2@example.com", "phone": "9111111111", "password": "password123"}
    assert api.post("/auth/register", json=body).status_code == 409
    assert api.post("/auth/register", json=body | {"phone": "abc"}).status_code == 422
    assert api.post("/auth/login", json=body | {"password": "wrong-pass"}).status_code == 401
    assert api.get("/reservations/9999", headers=world[1]).status_code == 404

def test_concurrent_booking(world):
    def attempt(_):
        with Session() as db:
            try: s.book(db, 2, world[2], date.today() + timedelta(1), date.today() + timedelta(3)); return 1
            except s.DomainError: return 0
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(attempt, range(2))) == 1