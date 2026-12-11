import os, bcrypt
from app.db import Session
from app.models import User, Category, Car

pw = os.environ["SEED_PASSWORD"]
h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()
with Session.begin() as db:
    for i, r in enumerate(["admin", "staff", "customer"]):
        db.add(User(name=r, email=f"{r}@example.com", phone=f"900000000{i}", password_hash=h, role=r))
    c = Category(name="Hatchback"); db.add(c); db.flush()
    db.add(Car(registration="UP-DEMO-001", model="Swift", category_id=c.id, daily_rate=1500))
