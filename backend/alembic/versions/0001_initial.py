from alembic import op
import sqlalchemy as sa

revision, down_revision = "0001", None

def col(name, type_, *a, **k): return sa.Column(name, type_, *a, nullable=False, **k)
def pk(): return sa.Column("id", sa.Integer, primary_key=True)
def fk(name, target): return col(name, sa.Integer, sa.ForeignKey(target), index=True)
def period(): return col("start_date", sa.Date), col("end_date", sa.Date), sa.CheckConstraint("end_date > start_date")
S, M = sa.String, sa.Numeric

def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table("users", pk(), col("name", S(100)), col("email", S(254), unique=True),
        col("phone", S(16), unique=True), col("password_hash", S(100)), col("role", S(10)),
        sa.CheckConstraint("role IN ('customer','staff','admin')"))
    op.create_table("categories", pk(), col("name", S(50), unique=True))
    op.create_table("cars", pk(), col("registration", S(20), unique=True), col("model", S(100)),
        col("category_id", sa.Integer, sa.ForeignKey("categories.id")), col("daily_rate", M(10, 2)),
        col("status", S(20)), sa.CheckConstraint("daily_rate > 0"))
    op.create_table("reservations", pk(), fk("user_id", "users.id"), fk("car_id", "cars.id"), *period(),
        col("daily_rate", M(10, 2)), col("total", M(12, 2)), col("status", S(10)))
    op.execute("""ALTER TABLE reservations ADD CONSTRAINT no_double_booking EXCLUDE USING gist
        (car_id WITH =, daterange(start_date, end_date, '[)') WITH &&) WHERE (status = 'active')""")
    op.create_table("maintenance", pk(), fk("car_id", "cars.id"), *period(), col("note", S(200)))

def downgrade():
    for t in ["maintenance", "reservations", "cars", "categories", "users"]:
        op.drop_table(t)
