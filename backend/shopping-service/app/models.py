
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    Date,
    Numeric,
    ForeignKey,
    UniqueConstraint,
    func,
    Boolean,
)

from app.database import Base


class ShoppingItemModel(Base):
    __tablename__ = "shopping_items"

    id = Column(Integer, primary_key=True, index=True)

    family_id = Column(Integer, nullable=False, index=True)

    source_expense_id = Column(
        Integer,
        nullable=True,
        unique=True,
        index=True,
    )

    created_by = Column(String, nullable=False)
    created_by_email = Column(String, nullable=True)

    name = Column(String, nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    category = Column(String, nullable=True)

    estimated_price = Column(Numeric(12, 2), nullable=True)
    actual_price = Column(Numeric(12, 2), nullable=True)

    planned_date = Column(DateTime(timezone=True), nullable=True)

    is_purchased = Column(Boolean, default=False, nullable=False)
    purchased_at = Column(DateTime(timezone=True), nullable=True)

    last_email_reminder_date = Column(Date, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class ProcessedEventModel(Base):
    __tablename__ = "processed_events"

    event_id = Column(String, primary_key=True)
    event_type = Column(String, nullable=False)

    processed_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class FamilyMemberCacheModel(Base):
    """Локальний кеш зареєстрованих учасників родин."""

    __tablename__ = "family_members"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(Integer, nullable=False, unique=True, index=True)
    family_id = Column(Integer, nullable=False, index=True)

    email = Column(String, nullable=False)
    username = Column(String, nullable=True)
    role = Column(String, nullable=True)

    has_google_oauth = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )



class ReminderEmailLogModel(Base):
    """Журнал успішно відправлених щоденних дайджестів."""

    __tablename__ = "reminder_email_logs"

    __table_args__ = (
        UniqueConstraint(
            "family_id",
            "recipient_email",
            "reminder_date",
            name="uq_reminder_family_recipient_date",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    family_id = Column(Integer, nullable=False, index=True)
    recipient_email = Column(String, nullable=False)
    reminder_date = Column(Date, nullable=False, index=True)

    sent_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
