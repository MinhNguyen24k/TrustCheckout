"""Shared in-memory test database (Phase 2).

Single SQLite in-memory engine (StaticPool) shared by conftest's
``get_db`` override and by helpers that insert membership rows
directly. Kept in its own module so both can import the SAME engine
— two engines would mean two different empty databases.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
