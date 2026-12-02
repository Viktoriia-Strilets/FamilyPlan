"""Фабрика підключення до БД: єдина реалізація для всіх сервісів."""

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker


def create_db(default_url: str):
    """Повертає (engine, SessionLocal, Base, get_db) для сервісу.

    URL береться зі змінної DATABASE_URL, інакше використовується default_url.
    """
    engine = create_engine(os.getenv("DATABASE_URL", default_url))
    session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    base = declarative_base()

    def get_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    return engine, session_local, base, get_db
