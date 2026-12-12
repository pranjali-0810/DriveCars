"""HTTP layer: schemas, auth, routes."""
import os, logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
import bcrypt, jwt
from fastapi import FastAPI, Depends, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .db import get_db
from .models import *
from . import services as svc
from .services import DomainError

SECRET = os.environ["JWT_SECRET"]
if len(SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters")
app = FastAPI(title="DriveEasy Rentals")
app.add_middleware(CORSMiddleware, allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")],
                   allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])

def error(status, code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, status)

@app.exception_handler(DomainError)
def domain(_, e): return error(e.status, e.code, e.message)

@app.exception_handler(RequestValidationError)
def invalid(_, e):  # never echo input (may contain passwords)
    return error(422, "validation", "; ".join(f"{x['loc'][-1]}: {x['msg']}" for x in e.errors()))

@app.exception_handler(Exception)
def crash(request: Request, e):
    logging.error("%s %s failed: %s", request.method, request.url.path, type(e).__name__)
    return error(500, "server_error", "Something went wrong")

class Out(BaseModel): model_config = ConfigDict(from_attributes=True)
class Register(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone: str = Field(pattern=r"^\+?[0-9]{10,15}$")
    password: str = Field(min_length=8)
    @field_validator("password")
    @classmethod
    def short_enough(cls, v):
        if len(v.encode()) > 72: raise ValueError("at most 72 bytes")
        return v
class Login(BaseModel): email: EmailStr; password: str
class UserOut(Out): id: int; name: str; email: str; phone: str; role: str
class CategoryIn(BaseModel): name: str = Field(min_length=1, max_length=50)
class CategoryOut(Out): id: int; name: str
class CarIn(BaseModel):
    registration: str = Field(min_length=3, max_length=20)
    model: str = Field(min_length=1, max_length=100)
    category_id: int
    daily_rate: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    status: Literal["available", "out_of_service"] = "available"
class CarPatch(BaseModel):
    daily_rate: Decimal | None = Field(None, gt=0, max_digits=10, decimal_places=2)
    category_id: int | None = None
    status: Literal["available", "out_of_service"] | None = None
class CarOut(Out): id: int; registration: str; model: str; category_id: int; daily_rate: Decimal; status: str
class Period(BaseModel): car_id: int; start_date: date; end_date: date
class MaintIn(Period): note: str = Field("", max_length=200)
class MaintOut(Out, MaintIn): id: int
class ResOut(Out, Period): id: int; user_id: int; daily_rate: Decimal; total: Decimal; status: str

def current_user(cred=Depends(HTTPBearer(auto_error=False)), db=Depends(get_db)):
    try:
        uid = int(jwt.decode(cred.credentials, SECRET, algorithms=["HS256"])["sub"])
    except Exception:
        raise DomainError(401, "unauthenticated", "Sign in required")
    user = db.get(User, uid)
    if not user: raise DomainError(401, "unauthenticated", "Sign in required")
    return user

def role(*allowed):
    def check(u=Depends(current_user)):
        if u.role not in allowed: raise DomainError(403, "forbidden", "Not permitted")
        return u
    return check
admin, staff, customer = role("admin"), role("staff", "admin"), role("customer")

def save(db, obj):
    db.add(obj)
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise DomainError(409, "conflict", "Duplicate or invalid reference (email, phone, name, registration or category)")
    return obj

Limit = Query(20, ge=1, le=100); Offset = Query(0, ge=0)
def page(db, q, model, limit, offset):
    return db.scalars(q.order_by(model.id).limit(limit).offset(offset)).all()

@app.post("/auth/register", status_code=201, response_model=UserOut)
def register(b: Register, db=Depends(get_db)):
    return save(db, User(name=b.name, email=b.email.lower(), phone=b.phone,
        password_hash=bcrypt.hashpw(b.password.encode(), bcrypt.gensalt()).decode()))

@app.post("/auth/login")
def login(b: Login, db=Depends(get_db)):
    u = db.scalar(select(User).where(User.email == b.email.lower()))
    pw = b.password.encode()
    if not u or len(pw) > 72 or not bcrypt.checkpw(pw, u.password_hash.encode()):
        raise DomainError(401, "bad_credentials", "Wrong email or password")
    exp = datetime.now(timezone.utc) + timedelta(hours=2)
    return {"token": jwt.encode({"sub": str(u.id), "exp": exp}, SECRET, "HS256"), "role": u.role}

@app.get("/auth/me", response_model=UserOut)
def me(u=Depends(current_user)): return u

@app.get("/categories", response_model=list[CategoryOut])
def categories(db=Depends(get_db)): return db.scalars(select(Category).limit(100)).all()

@app.post("/categories", status_code=201, response_model=CategoryOut, dependencies=[Depends(admin)])
def add_category(b: CategoryIn, db=Depends(get_db)): return save(db, Category(name=b.name))

@app.get("/cars", response_model=list[CarOut])
def cars(start_date: date | None = None, end_date: date | None = None, category_id: int | None = None,
         max_price: Decimal | None = None, limit: int = Limit, offset: int = Offset, db=Depends(get_db)):
    if (start_date is None) != (end_date is None):
        raise DomainError(422, "invalid_dates", "Give both dates or neither")
    if start_date: svc.check_dates(start_date, end_date)
    q = svc.available_cars(start_date, end_date) if start_date else select(Car)
    if category_id: q = q.where(Car.category_id == category_id)
    if max_price is not None: q = q.where(Car.daily_rate <= max_price)
    return page(db, q, Car, limit, offset)

@app.post("/cars", status_code=201, response_model=CarOut, dependencies=[Depends(admin)])
def add_car(b: CarIn, db=Depends(get_db)): return save(db, Car(**b.model_dump()))

@app.patch("/cars/{car_id}", response_model=CarOut)
def edit_car(car_id: int, b: CarPatch, u=Depends(staff), db=Depends(get_db)):
    changes = b.model_dump(exclude_none=True)
    if u.role == "staff" and set(changes) - {"status"}:
        raise DomainError(403, "forbidden", "Staff may only change status")
    car = svc.lock_car(db, car_id)
    for k, v in changes.items(): setattr(car, k, v)
    return save(db, car)

@app.get("/maintenance", response_model=list[MaintOut], dependencies=[Depends(staff)])
def list_maint(limit: int = Limit, offset: int = Offset, db=Depends(get_db)):
    return page(db, select(Maintenance), Maintenance, limit, offset)

@app.post("/maintenance", status_code=201, response_model=MaintOut, dependencies=[Depends(admin)])
def add_maint(b: MaintIn, db=Depends(get_db)): return svc.schedule_maintenance(db, **b.model_dump())

@app.post("/reservations", status_code=201, response_model=ResOut)
def reserve(b: Period, u=Depends(customer), db=Depends(get_db)):
    return svc.book(db, u.id, **b.model_dump())

@app.get("/reservations", response_model=list[ResOut])
def reservations(upcoming: bool = False, limit: int = Limit, offset: int = Offset,
                 u=Depends(current_user), db=Depends(get_db)):
    q = select(Reservation)
    if u.role == "customer": q = q.where(Reservation.user_id == u.id)
    if upcoming: q = q.where(Reservation.end_date > date.today(), Reservation.status == "active")
    return page(db, q, Reservation, limit, offset)

def owned(db, rid, u):
    r = db.get(Reservation, rid, with_for_update=True)
    if not r or (u.role == "customer" and r.user_id != u.id):
        raise DomainError(404, "not_found", "Reservation not found")
    return r

@app.get("/reservations/{rid}", response_model=ResOut)
def reservation(rid: int, u=Depends(current_user), db=Depends(get_db)): return owned(db, rid, u)

@app.post("/reservations/{rid}/cancel", response_model=ResOut)
def cancel(rid: int, u=Depends(role("customer", "admin")), db=Depends(get_db)):
    return svc.cancel(db, u, owned(db, rid, u))

class FineIn(BaseModel):
    reservation_id: int
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    reason: Literal["late_return", "damage", "cleaning", "other"]
    note: str = Field("", max_length=200)
class FinePatch(BaseModel): status: Literal["paid", "waived"]
class FineOut(Out, FineIn): id: int; status: str; issued_on: date

@app.post("/fines", status_code=201, response_model=FineOut, dependencies=[Depends(staff)])
def add_fine(b: FineIn, db=Depends(get_db)): return svc.issue_fine(db, **b.model_dump())

@app.get("/fines", response_model=list[FineOut])
def fines(status: Literal["unpaid", "paid", "waived"] | None = None, limit: int = Limit,
          offset: int = Offset, u=Depends(current_user), db=Depends(get_db)):
    q = select(Fine)
    if u.role == "customer":  # customers see only fines on their own reservations
        q = q.join(Reservation, Reservation.id == Fine.reservation_id).where(Reservation.user_id == u.id)
    if status: q = q.where(Fine.status == status)
    return page(db, q, Fine, limit, offset)

@app.patch("/fines/{fine_id}", response_model=FineOut)
def settle(fine_id: int, b: FinePatch, u=Depends(staff), db=Depends(get_db)):
    return svc.settle_fine(db, fine_id, b.status, u)
