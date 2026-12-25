import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

BASE = Path(__file__).resolve().parents[1]
load_dotenv(BASE / ".env")
url = os.getenv("DATABASE_URL", f"sqlite:///{(BASE / 'rescue.db').as_posix()}")
if url.startswith("postgres://"):
    url = url.replace("postgres://", "postgresql+psycopg://", 1)
elif url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {}, pool_pre_ping=True)
Session = sessionmaker(bind=engine, expire_on_commit=False)


class BaseModelDB(DeclarativeBase):
    pass
