from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    UniqueConstraint,
)

from app.database import Base


class ExpenseFactModel(Base):
    """Локальна проєкція фактичних витрат із Budget Service."""

    __tablename__ = "expense_facts"

    id = Column(Integer, primary_key=True, index=True)

    expense_id = Column(Integer, nullable=False, index=True)
    family_id = Column(Integer, nullable=False, index=True)

    category = Column(String, nullable=False, default="Загальні")
    amount = Column(Float, nullable=False, default=0.0)
    is_planned = Column(Integer, nullable=False, default=0)
    period = Column(String(7), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "family_id",
            "expense_id",
            name="uq_family_expense_fact",
        ),
    )


class ExpenseReportModel(Base):
    __tablename__ = "expense_reports"

    id = Column(Integer, primary_key=True, index=True)

    family_id = Column(Integer, nullable=False, index=True)
    period = Column(String(7), nullable=False)

    total_spent = Column(Float, nullable=False, default=0.0)
    recommendations_text = Column(String, nullable=True)


class CategoryStatisticsModel(Base):
    __tablename__ = "category_statistics"

    id = Column(Integer, primary_key=True, index=True)

    family_id = Column(Integer, nullable=False, index=True)

    category = Column(String, nullable=False, index=True)
    total_amount = Column(Float, nullable=False, default=0.0)
    period = Column(String(7), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "family_id",
            "category",
            "period",
            name="uq_family_category_period",
        ),
    )


class ProcessedEventModel(Base):
    """Inbox table preventinga duplicate application of RabbitMQ messages."""

    __tablename__ = "processed_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(36), nullable=False, unique=True, index=True)
    event_type = Column(String(100), nullable=False)