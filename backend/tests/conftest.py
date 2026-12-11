import os, pytest
from dotenv import load_dotenv
load_dotenv()
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]  # wiped on every test
os.environ.setdefault("JWT_SECRET", "t" * 40)
