"""Business rules. No HTTP code here."""
from datetime import date
from sqlalchemy import select, exists
from sqlalchemy.exc import IntegrityError
from .models import Car, Reservation, Maintenance, Fine

class DomainError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message

def check_dates(start, end, today=None):
    if end <= start:
        raise DomainError(422, "invalid_dates", "End date must be after start date")
    if start < (today or date.today()):
        raise DomainError(422, "past_date", "Start date cannot be in the past")

def overlaps(a_start, a_end, b_start, b_end):
    return a_start < b_end and b_start < a_end  # [start, end)

def total_price(rate, start, end):
    return rate * (end - start).days

def can_cancel(status, start, today=None):
    return status == "active" and (today or date.today()) < start

def _clash(model, car_id, start, end):
    q = [model.car_id == car_id, model.start_date < end, model.end_date > start]
    if model is Reservation:
        q.append(model.status == "active")
    return exists().where(*q)

def available_cars(start, end):
    q = select(Car).where(Car.status == "available")
    if start:
        q = q.where(~_clash(Reservation, Car.id, start, end),
                    ~_clash(Maintenance, Car.id, start, end))
    return q

def lock_car(db, car_id):
    # Row lock serialises bookings and maintenance for one car.
    car = db.scalar(select(Car).where(Car.id == car_id).with_for_update())
    if not car:
        raise DomainError(404, "not_found", "Car not found")
    return car

def book(db, user_id, car_id, start, end):
    check_dates(start, end)
    car = lock_car(db, car_id)
    if car.status != "available" or any(
            db.scalar(select(_clash(m, car_id, start, end))) for m in (Reservation, Maintenance)):
        raise DomainError(409, "unavailable", "Car is not available for these dates")
    r = Reservation(user_id=user_id, car_id=car_id, start_date=start, end_date=end,
                    daily_rate=car.daily_rate, total=total_price(car.daily_rate, start, end))
    db.add(r)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise DomainError(409, "unavailable", "Car is not available for these dates")
    return r

def cancel(db, user, reservation):
    if not can_cancel(reservation.status, reservation.start_date):
        raise DomainError(409, "not_cancellable", "Only active reservations can be cancelled, before the start date")
    reservation.status = "cancelled"
    db.commit()
    return reservation

def schedule_maintenance(db, car_id, start, end, note):
    check_dates(start, end)
    lock_car(db, car_id)
    if db.scalar(select(_clash(Reservation, car_id, start, end))):
        raise DomainError(409, "has_reservations", "Active reservations exist in this period")
    m = Maintenance(car_id=car_id, start_date=start, end_date=end, note=note)
    db.add(m)
    db.commit()
    return m

def issue_fine(db, reservation_id, amount, reason, note):
    r = db.get(Reservation, reservation_id)
    if not r:
        raise DomainError(404, "not_found", "Reservation not found")
    if r.status != "active" or r.start_date > date.today():
        raise DomainError(409, "fine_not_allowed", "Fines need an active rental that has already started")
    fine = Fine(reservation_id=reservation_id, amount=amount, reason=reason, note=note)
    db.add(fine)
    db.commit()
    return fine

def settle_fine(db, fine_id, new_status, user):
    fine = db.get(Fine, fine_id, with_for_update=True)
    if not fine:
        raise DomainError(404, "not_found", "Fine not found")
    if new_status == "waived" and user.role != "admin":
        raise DomainError(403, "forbidden", "Only an admin can waive a fine")
    if fine.status != "unpaid":
        raise DomainError(409, "already_settled", "This fine is already settled")
    fine.status = new_status
    db.commit()
    return fine
